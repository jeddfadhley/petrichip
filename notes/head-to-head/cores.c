/* The processor side of the head to head. Plain C, no SDK: every loop here is
   meant to own its core and run from SRAM with interrupts off. */
#include <stdint.h>
#define IN      (*(volatile uint32_t *)0xD0000004)   /* SIO GPIO_IN */
#define OUT_SET (*(volatile uint32_t *)0xD0000014)
#define CVR     (*(volatile uint32_t *)0xE000E018)   /* SysTick, counts down at clk_sys */

/* Job 3a. All 12 lines on one core. `next` is a lower bound on the earliest
   deadline, so an edge only writes that line's deadline. Times are the 24-bit
   SysTick value shifted up by 8, so differences wrap correctly. */
void watch12(const uint32_t *limit, uint32_t *dead, uint32_t alarm, volatile uint32_t *who)
{
    uint32_t prev = IN, now = -(CVR << 8), next = now;
    for (int i = 0; i < 12; i++) dead[i] = now + limit[i];
    for (;;) {
        uint32_t in = IN;
        now = -(CVR << 8);
        uint32_t c = (in ^ prev) & 0xFFF;
        if (c) {
            const uint32_t *l = limit;
            uint32_t *d = dead;
            prev = in;
            do {
                if (c & 1) *d = now + *l;
                d++, l++;
            } while (c >>= 1);
        } else if ((int32_t)(now - next) >= 0) {
            next = now + 0x40000000;
            for (int i = 0; i < 12; i++) {
                uint32_t d = dead[i];
                if ((int32_t)(now - d) >= 0) {
                    OUT_SET = alarm;
                    *who = i;
                    for (;;) ;
                }
                if ((int32_t)(d - next) < 0) next = d;
            }
        }
    }
}

/* Six lines (pins 6-11) on one core, about the same time for every pass. */
#define LINE(i)                                              \
    if (c >> (6 + (i)) & 1) dead[i] = now + limit[i];        \
    else if ((int32_t)(now - dead[i]) >= 0) { n = i; goto out; }
void watch6(const uint32_t *limit, uint32_t *dead, uint32_t alarm, volatile uint32_t *who)
{
    uint32_t prev = IN, now = -(CVR << 8), n;
    for (int i = 0; i < 6; i++) dead[i] = now + limit[i];
    for (;;) {
        uint32_t in = IN, c = in ^ prev;
        now = -(CVR << 8);
        prev = in;
        LINE(0) LINE(1) LINE(2) LINE(3) LINE(4) LINE(5)
    }
out:
    OUT_SET = alarm;
    *who = n;
    for (;;) ;
}

/* Job 5. Bus events from a state machine: bit 0 SCL, bit 1 SDA, one word per
   change. n counts the bits of a byte (9 is the ACK); 0 or 1 is a byte
   boundary, where a START or STOP is legal. */
#define EV_COUNT (*(volatile uint32_t *)0x50200000)
#define EV       (*(volatile uint32_t *)0x50200020)
void referee(uint32_t alarm, volatile uint32_t *fault)
{
    enum { IDLE, ADDR, READ, WRITE, HUNT };
    uint32_t old = 3, st = IDLE, n = 0, rw = 0;
    for (;;) {
        while (!EV_COUNT) ;
        uint32_t e = EV, up = e & ~old, down = old & ~e, why = 0;
        old = e;
        if (up & 1) {                               /* SCL rise: take the bit */
            if (st == IDLE || st == HUNT) continue;
            uint32_t sda = e >> 1;
            if (++n == 8) rw = sda;
            if (n == 9 && sda && st != READ) why = 3;   /* NACK */
        } else if (down & 1) {                      /* SCL fall */
            if (n == 9) {
                n = 0;
                if (st == ADDR) st = rw ? READ : WRITE;
            }
        } else if (e & 1) {                         /* SDA moved while SCL is high */
            if (st == IDLE) {
                if (down) st = ADDR, n = 0;
            } else if (st == HUNT) {
                if (up) st = IDLE;
            } else if (n >= 2) {
                why = down ? 1 : 2;
            } else {
                st = down ? ADDR : IDLE;
                n = 0;
            }
        }
        if (why) {
            OUT_SET = alarm;
            *fault = why;
            st = HUNT;
        }
    }
}
