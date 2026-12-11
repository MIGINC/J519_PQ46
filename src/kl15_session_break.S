# At KL15 on, end the LIN session that carried a rain close and start a new one.
#
# Bench, 1K0 on the G4 alone (captures/g4-2026-10-17/RUNS.md): after a parked rain close,
# the 1K0 holds its close request until it sees arm 0, and clears it 1.1 s later. A KL15 on
# inside the session that carried that clear wedges it (a2-x7 x2, a2-x30, a2g, a2h), whatever
# the delay. A go-to-sleep (3C 00 FF or 3C 00 00), at least 1 s of silence, then a new woken
# session lets the 1K0 cold-start (valid = 0 for ~3 s), and it doesn't wedge (a2b, a2c x2,
# a2d, a2e, a2f). a2p played exactly this at the key-on: rain closing intact, first rain on
# dry glass detected. So the 1K0's wedge is "KL15 on in the close's session", and the
# kl15-soon "10 s window" was the PQ47's 10 s unlock session in disguise.
#
# Stock: the unlock session (which delivers arm 0 and carries the clear) is still running
# when the key goes on, so lin_schedule_manager just keeps it running and the 0x30 KL15 bit
# goes to 1 mid-session. Every wet park followed by a key-on within ~10 s of the unlock wedges.
#
# Patched: the 10 ms task (FUN_0000C1DC) calls session_break in place of
# lin_schedule_manager (0x1626C).
#
#   SEEN:  while LIN runs, set when the 0x22 byte 1 just received (0x8D73) has the close
#          request (bit 4); cleared whenever LIN is stopped.
#   edge:  KL15 0 -> 1 with LIN running and SEEN set -> lin_schedule_stop(0), STATE 1.
#          The driver ends the session as at any session end: drain, the stock go-to-sleep
#          (FUN_0004FFC0, 3C 00 FF.., or 3C 00 00.. with close-then-sleep), lin_bus_sleep,
#          which clears lin_subsystem_state bit 0.
#   STATE 1, stopping: lin_schedule_manager is skipped until bit 0 drops (stock would
#          restart at once with KL15 on, and the driver would then skip the go-to-sleep).
#          STOP_TICKS without the drop gives up and runs stock.
#   STATE 2, silence: lin_schedule_manager is skipped for HOLD_TICKS, then runs stock,
#          which sees KL15 on with the bus stopped and starts a new session (wake pulse,
#          first 0x30 with KL15 1), as on any key-on after a park.
#   KL15 off during STATE 2 ends the hold early; stock run-on logic takes over.
#
# Untouched: every session without a close request in it (a dry park, a key-on after the
# unlock session has ended, which is the car's "1st"), any KL15 edge but 0 -> 1, the
# coding-switch path, J393's arm and the close itself. What a break costs: ~1.1 s with the bus
# asleep (KCAN RLS status "unavailable", no DTC: rls_wiper_report_dtcs returns early while
# bit 0 is clear), then the 1K0's ~3 s cold start, like any key-on after a long park.
#
# SEEN's raw byte is not cleared at a session's end, so a new session's first ticks can see
# the last one's close bit. That can only arm a break in a session that followed a close, and
# the 1K0 holds its request across sessions until arm 0 anyway (a2h).
#
# Private RAM: 0xFFFF7120..7124, in the never-touched gap 0xFFFF70F6..7127 (drl-ramp
# 7100..7107, drl-unlock 7108/7109, kl15-edge 7110/7111, close-then-sleep 7118). Not
# initialised at power-on: SEEN counts only as MAGIC, a STATE above 2 is treated as 0
# (a garbage 1 or 2 holds LIN off for at most 2.55 s after boot, COUNT being a u8), and PREV_KL15 is rewritten on the first tick, while LIN is still stopped after a cold boot.

        .set GP,         0xFFFFF098
        .set KL15,       0xFFFF7F15      # u8 0/1, kl15_on
        .set LIN_STATE,  0xFFFFA41D      # lin_subsystem_state, bit 0 = schedule running
        .set RX22_B1,    0xFFFF8D73      # 0x22 byte 1 as received, bit 4 = close request
        .set SEEN,       0xFFFF7120      # u16, MAGIC = close request seen this session
        .set MAGIC,      0x5E55
        .set STATE,      0xFFFF7122      # u8, 0 idle, 1 stopping, 2 silence
        .set COUNT,      0xFFFF7123      # u8, ticks left in STATE 1 / 2
        .set PREV_KL15,  0xFFFF7124      # u8, KL15 at the last tick
        .set STOP_TICKS, 50              # x 10 ms: drain + go-to-sleep take ~60..130 ms
        .set HOLD_TICKS, 110             # x 10 ms of silence (bench: 1 s was enough, a2f/a2p)

# extern lin_schedule_manager = 0x0001626C
# extern lin_schedule_stop    = 0x000509FE

# ---- the call site in the 10 ms task ----------------------------------------
# expect 0000C200: 80 ff 6c a0
        .section .at_0000C200, "ax"
        jarl    session_break, lp       # was jarl lin_schedule_manager, lp

# ---- the stub, in the erased flash after close-then-sleep's ------------------
        .section .at_00055800, "ax"

# Every exit is a tail call or jmp [lp]: lp = 0xC204 throughout. r10..r13 are caller-saved
# and dead between the task's calls.
session_break:
        ld.bu   LIN_STATE-GP[gp], r10
        andi    1, r10, r10             # r10 = LIN running
        ld.bu   KL15-GP[gp], r11
        andi    1, r11, r11             # r11 = KL15 now
        ld.bu   PREV_KL15-GP[gp], r12   # r12 = KL15 at the last tick
        st.b    r11, PREV_KL15-GP[gp]
        ld.bu   STATE-GP[gp], r13
        cmp     1, r13
        be      stopping
        cmp     2, r13
        be      silence

# STATE 0 (or power-on garbage)
        st.b    r0, STATE-GP[gp]
        cmp     0, r10
        bnz     1f
        st.h    r0, SEEN-GP[gp]         # bus stopped: no session, nothing seen
        jr      lin_schedule_manager
1:      tst1    4, RX22_B1-GP[gp]
        bz      2f
        mov     MAGIC, r13
        st.h    r13, SEEN-GP[gp]
2:      cmp     0, r11
        bz      9f                      # KL15 off
        cmp     0, r12
        bnz     9f                      # no 0 -> 1 edge
        ld.hu   SEEN-GP[gp], r13
        mov     MAGIC, r12
        cmp     r12, r13
        bne     9f                      # no close in this session: stock
        st.h    r0, SEEN-GP[gp]
        mov     1, r13
        st.b    r13, STATE-GP[gp]
        mov     STOP_TICKS, r13
        st.b    r13, COUNT-GP[gp]
        mov     0, r6
        jr      lin_schedule_stop       # returns to the task; manager skipped this tick
9:      jr      lin_schedule_manager

stopping:
        cmp     0, r10
        bz      3f                      # bit 0 dropped: the session is over
        ld.bu   COUNT-GP[gp], r13
        add     -1, r13
        st.b    r13, COUNT-GP[gp]
        bnz     8f                      # wait, manager skipped
        st.b    r0, STATE-GP[gp]        # never stopped: give up, run stock
        jr      lin_schedule_manager
3:      mov     2, r13
        st.b    r13, STATE-GP[gp]
        mov     HOLD_TICKS, r13
        st.b    r13, COUNT-GP[gp]
8:      jmp     [lp]

silence:
        cmp     0, r11
        bz      4f                      # KL15 went off: stock run-on
        ld.bu   COUNT-GP[gp], r13
        add     -1, r13
        st.b    r13, COUNT-GP[gp]
        bnz     8b                      # still quiet, manager skipped
4:      st.b    r0, STATE-GP[gp]
        jr      lin_schedule_manager    # KL15 on, bus stopped -> new session
