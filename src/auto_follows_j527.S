# With KL15 off, keep passing the stalk's auto and sensitivity to the LIN devices
# (findings/28 §1, findings/30), the way the B6 does.
#
# Stock: FUN_00048A22 builds the stalk part of 0x30 every tick. With KL15 on it
# writes auto 0x7E9D and sensitivity 0x7E9B from 0x2C1 (J527). The KL15-off
# branch (0x48C88) zeroes tip, stage 1/2 and wash but never writes auto or
# sensitivity. So the 1K0 and the 3AC park with "KL15 0, armed, auto 1, sens n",
# frozen until the next KL15 on, a state the B6 never sends. At that KL15 on the
# PQ47 gives no auto 0->1 edge. On the car (findings/30) the motor ignored the
# sensor's wipe requests until it saw one.
#
# Patched: the KL15-off branch also writes 0x7E9D and 0x7E9B from 0x2C1, with the
# KL15-on branch's own logic and gates. J527 drops auto at KL15 off and sends
# sensitivity 1, then 0. So the sensor now parks with auto 0, and the next
# KL15 on gives it auto 0->1 and sensitivity 0->n, as the B6 does.
#
#   gate  0x887E bit 3 set   (0x2C1 seen since power-on)
#         0x9AF0 bit 2 clear (the post-KL15-off window, closed on the car)
#   sens  0x8552 & 0x0F      (0x2C1 byte 2)
#   auto  0x8551 bit 1       (0x2C1 byte 1), or the stock substitute:
#         ((0x8534 << 6) >> 12) & 0x80001 == 0x80001 && 0x7EFF && !0x7F04
#
# Untouched: the shadows 0xA370 bit 3 / 0xA348, which the branch still clears as
# stock; the J527-missing writers FUN_00048E88 / FUN_00048D9A, which still zero both
# while KCAN is silent; everything with KL15 on. Stock wraps each byte store in
# critical_enter/leave. A single st.b is atomic on the V850, so the stub doesn't.

        .set GP,       0xFFFFF098
        .set A370,     0xFFFFA370      # 0x2C1 shadow, bit 3 = auto
        .set A348,     0xFFFFA348      # u16 sensitivity shadow
        .set RX_B1,    0xFFFF8551      # 0x2C1 byte 1
        .set RX_B2,    0xFFFF8552      # 0x2C1 byte 2
        .set SUBST,    0xFFFF8534      # u32, the stock substitute source
        .set F7EFF,    0xFFFF7EFF
        .set F7F04,    0xFFFF7F04
        .set SEEN,     0xFFFF887E      # bit 3: 0x2C1 received since power-on
        .set WINDOW,   0xFFFF9AF0      # bit 2: post-KL15-off window
        .set AUTO,     0xFFFF7E9D      # 0x30 auto
        .set SENS,     0xFFFF7E9B      # 0x30 sensitivity

# ---- the KL15-off branch of FUN_00048A22 -------------------------------------
# expect 00048C88: c4 9f d8 b2 64 17 b0 b2
        .section .at_00048C88, "ax"
        jarl    stalk_off, lp           # was clr1 3, A370 / st.h r2(=0), A348
        nop
        nop

# ---- the stub, in the erased flash after kl15-edge's -------------------------
        .section .at_00055600, "ax"

# Leaf. Uses r6, r7, r10, r11: dead here (r27..r29 are live, and untouched).
stalk_off:
        clr1    3, A370-GP[gp]          # the two stock stores it replaces
        st.h    r0, A348-GP[gp]
        tst1    3, SEEN-GP[gp]
        bz      9f
        tst1    2, WINDOW-GP[gp]
        bnz     9f
        ld.bu   RX_B2-GP[gp], r7
        andi    0xF, r7, r7
        mov     1, r6
        tst1    1, RX_B1-GP[gp]
        bnz     1f
        ld.w    SUBST-GP[gp], r10
        shl     6, r10
        shr     12, r10
        mov     0x80001, r11
        and     r11, r10
        cmp     r11, r10
        bne     0f
        ld.bu   F7EFF-GP[gp], r10
        cmp     r0, r10
        be      0f
        ld.bu   F7F04-GP[gp], r10
        cmp     r0, r10
        be      1f
0:      mov     0, r6
1:      st.b    r6, AUTO-GP[gp]
        st.b    r7, SENS-GP[gp]
9:      jmp     [lp]
