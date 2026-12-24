@ Job 3b on an RP2040: two lines on one whole core, in constant time.
@ r0 SIO base, r1 last levels, r2/r3 passes left for line A/B, r4/r5 their
@ reload values, r8 alarm mask. A pass is 13 cycles whether or not a line
@ changed. 8 passes and the branch back are 106.
    .syntax unified
    .thumb
    .text
    .global watch2
    .thumb_func
watch2:
    mov  r8, r3
    movs r4, r1
    movs r5, r2
    movs r2, r4
    movs r3, r5
    ldr  r1, [r0, #4]
loop:
    .rept 8
    ldr  r6, [r0, #4]
    eors r1, r6
    lsls r7, r1, #(32 - PIN_A)
    bcc  1f
    mov  r2, r4
1:  subs r2, #1
    bmi  dead
    lsls r7, r1, #(31 - PIN_A)
    bcc  1f
    mov  r3, r5
1:  subs r3, #1
    bmi  dead
    mov  r1, r6
    .endr
    b    loop
dead:
    mov  r7, r8
    str  r7, [r0, #0x14]
stay:
    b    stay
