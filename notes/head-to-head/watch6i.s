@ Job 3a, a better core loop (from the review): six watchdog lines on one core,
@ the other six stay on PIO state machines. The lines are on GPIO 8-13 so
@ one register, IO_BANK0 INTR1, holds all their latched edge bits (RP2350
@ datasheet 9.5 and the INTR1 table: four bits a pin, bit 2 EDGE_LOW, bit 3
@ EDGE_HIGH, write 1 to clear). A latched edge cannot be missed however short
@ the pulse, so the core need not out-run the line.
@
@ A pass is the same length whether or not a line changed (5 cycles a line),
@ so time is counted in passes: r2-r7 passes left, r8-r12 and lr the reloads.
@ Entry: r0 = table of six reload counts.
    .syntax unified
    .thumb
    .text
    .global watch6i
    .thumb_func
watch6i:
    ldmia r0!, {r1, r2, r3, r4, r5, r6}
    mov  r8, r1
    mov  r9, r2
    mov  r10, r3
    mov  r11, r4
    mov  r12, r5
    mov  lr, r6
    mov  r7, r6
    mov  r6, r5
    mov  r5, r4
    mov  r4, r3
    mov  r3, r2
    mov  r2, r1
    ldr  r0, =0x40028234
    mov  sp, r0                 @ no stack is used: sp is the INTR1 pointer
    ldr  r1, [sp, #0]
    str  r1, [sp, #0]           @ drop edges from before the start
    .macro line cnt, reload, n, sh
    lsrs r1, r1, #\sh           @ carry = this line's edge flag
    bcc  1f
    mov  \cnt, \reload
1:  subs \cnt, #1
    bmi  fire
    .endm
loop:
    ldr  r1, [sp, #0]           @ latched edges of GPIO 8-15
    str  r1, [sp, #0]           @ clear exactly the ones just read
    lsrs r0, r1, #1
    orrs r1, r0                 @ bit 4i+2 = line i rose or fell
    line r2, r8, 0, 3
    line r3, r9, 1, 4
    line r4, r10, 2, 4
    line r5, r11, 3, 4
    line r6, r12, 4, 4
    line r7, lr, 5, 4
    b    loop
fire:                           @ ALARM first, then find the line
    ldr  r0, =0xD0000000
    movs r1, #1
    lsls r1, r1, #13
    str  r1, [r0, #0x14]        @ SIO GPIO_OUT_SET
    movs r1, #0                 @ r1 = the line whose count went below zero
    cmp  r2, #0
    blt  stay
    movs r1, #1
    cmp  r3, #0
    blt  stay
    movs r1, #2
    cmp  r4, #0
    blt  stay
    movs r1, #3
    cmp  r5, #0
    blt  stay
    movs r1, #4
    cmp  r6, #0
    blt  stay
    movs r1, #5
stay:
    b    stay
    .pool
