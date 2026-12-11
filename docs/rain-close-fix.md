# `rain-close-fix`: the rain sensor after a rain close

This recipe needs `3AA937087x__0475.sgo` (N, P, Q or R). It was tested in a car with the R file. It changes 281
bytes in 5 places and the application checksum. The details of the investigation are in the blog: [Fixing Rain Closing on the Passat B7](https://kanzentrale.com/blog/Rain+Closing+Fix).

## Why the sensor stays dead

The rain sensor `1K0 955 559` has a flag that a go-to-sleep frame (`3C`, NAD 0) sets. While the flag is set, the
sensor ignores KL15 in frame `0x30`, so it stays in its "ignition off" mode with no rain function. Only a wake-up
from sleep (a LIN wake while the sensor is asleep) or a power cut clears the flag.

After a parked rain close, the sensor holds its close request and stays awake. The BCM ends that session with its
go-to-sleep frame, so the flag is set, but the sensor does not sleep. At the unlock, the comfort module disarms the
sensor. The sensor clears the close request about 1 s later and goes back to its idle mode. This path does not clear
the flag. If the ignition comes on in the same LIN session, the BCM keeps that session running, and the sensor never
gets the wake-up that clears the flag.

If the session ends first (about 10 s after the unlock), the sensor sleeps on the quiet bus, the next ignition on
wakes it, and the fault does not occur.

## The two parts

| Part | Source | What it does |
|---|---|---|
| kl15-session-break | [`src/kl15_session_break.S`](../src/kl15_session_break.S) | The BCM remembers when a LIN session carried a close request (frame `0x22`, byte 1 bit 4). At ignition on in such a session, it stops the session (with the stock go-to-sleep frame), keeps LIN quiet for 1.1 s, then lets the stock code start a new session. The sensor wakes from sleep and clears the flag. Other ignition ons do not change. |
| auto-follows-j527 | [`src/auto_follows_j527.S`](../src/auto_follows_j527.S) | With the ignition off, the stock BCM freezes the stalk's auto and sensitivity in frame `0x30`. The patch keeps sending them from the stalk (J527, `0x2C1`), as the B6 BCM does. The sensor parks with auto off and sees auto go on at the next ignition on. This part alone does not fix the fault. It is in the tested file. |

| Address | Old → new | |
|---|---|---|
| `0x00C200` | `80 FF 6C A0` → `84 FF 00 96` | 10 ms task: `jarl lin_schedule_manager` → `jarl session_break` |
| `0x048C88` | 8 bytes | KL15-off branch: `clr1` / `st.h` → `jarl stalk_off; nop; nop` |
| `0x055600` | 84 bytes, was erased (`FF`) | `stalk_off` |
| `0x055800` | 186 bytes, was erased (`FF`) | `session_break` |
| `0x00601C` | `53 34` → `B3 D9` | application checksum (R; the tool calculates it) |

RAM: `0xFFFF7120`–`0xFFFF7124`, which the stock firmware does not use.

## Tests

- **Car**: Passat B7, 1K0 rain sensor (SW 0403), BCM HW 422 SW 0475 R, rain closing on. Since October 2026, as part
  of a file that also had a daytime running light change.
- **Bench**: with the rain sensor alone on a LIN master, an ignition on inside the session that carried the clear
  caused the fault every time. A go-to-sleep, at least 1 s of silence and a new session before the ignition on
  prevented it every time. This is the sequence that the patch sends.
- **Emulator**: the real BCM firmware and the real rain sensor firmware (SW 0402), a parked rain close, unlock, and
  an ignition on 7.5 s or 22 s after the unlock. Stock: the fault in every run with the ignition on at 7.5 s, none at
  22 s. With the patch: no fault, and rain closing still works.
