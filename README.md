# J519_PQ46

**A fix for the dead rain sensor after rain closing.** On a PQ46 car with the `3AA 937 087` body control module
(BCM, J519) and rain closing switched on, the automatic wipers sometimes do not work on the next drive after a
parked rain event. The windows closed correctly, but the rain sensor stays dead until you switch the ignition off and
on again. This repo has a tested firmware patch for the BCM that stops this, and a small tool that applies it to
**your own** stock flash file (SGO).

Tested in a Passat B7. The full investigation (how the fault was found, the rain sensor firmware, the emulator) is
in the blog: [Fixing Rain Closing on the Passat B7](https://kanzentrale.com/blog/Rain+Closing+Fix).

This repo contains no VW files. You supply the SGO. The tool refuses a file that is not one of the stock SGOs that
the patch was made for.

## Terms

- **J519, BCM**: the body control module (Bordnetzsteuergerät). Diagnostic address 09.
- **Rain closing** (Regenschließen): the car closes the windows and the sunroof when it rains while it is parked.
  You switch it on in the car menu. The comfort module (J393) arms the rain sensor when you switch the ignition off.
- **Rain sensor, RLS**: the rain and light sensor `1K0 955 559` behind the mirror. The BCM talks to it on LIN.
- **LIN session**: the time from when the BCM wakes the LIN bus until it sends the go-to-sleep frame.
- **KL15**: ignition on.
- **SGO**: the VW flash file for one part number and software version.
- **Emulator**: a software model of the BCM's microcontroller that runs the real BCM firmware, with the real rain
  sensor firmware on a simulated LIN bus.

## The fault

1. You park with rain closing on. It rains, and the rain sensor asks the car to close the windows. The windows close.
2. You unlock the car. The comfort module disarms the rain sensor, and the sensor clears its close request.
3. You switch the ignition on within a few seconds of the unlock, while the BCM still runs the LIN session in which
   the sensor cleared its request.
4. The sensor ignores the ignition. The automatic wipers do not work for the whole drive. The automatic lights still
   work, and no fault is stored.

If you wait about 20 s after the unlock before you switch the ignition on, the fault does not occur. The B6 BCM
(`3C8 937 049`) ends its LIN sessions differently, so it rarely shows the fault. A `5Q0` rain sensor does not show it.

The cause is in the rain sensor's firmware: a go-to-sleep frame that arrives while the close request keeps the sensor
awake sets a flag that masks the ignition, and only a wake-up from sleep clears it. The patch makes the BCM give the
sensor that wake-up. Read [`docs/rain-close-fix.md`](docs/rain-close-fix.md).

## Recipe

| Recipe | What it does | Tested |
|---|---|---|
| `rain-close-fix` | At ignition on, if the current LIN session carried a rain close, the BCM ends the session, keeps LIN quiet for 1.1 s and starts a new one. With the ignition off, the BCM also sends the stalk's auto and sensitivity to the sensor, as the B6 does. | In a car (Passat B7, SW 0475 R), since October 2026. In the emulator: no fault in any rain run (stock: the fault in every run with an early ignition on) |

The car ran this patch as part of a larger file that also had a daytime running light change in other places. The
rain closing bytes are the same.

## The SGO you need

The BCM must have **hardware 422** and **software 0475**. VCDS shows this in the component text, for example
`BCM PQ47 H++  422 0475`. Use the SGO with the same part number as your BCM:

| File | sha256 | Tested |
|---|---|---|
| `3AA937087R__0475.sgo` | `1b1acee73ea2a0c66dbd098c48b761902a940b32d03e7292a6630d09ef54e891` | In a car |
| `3AA937087Q__0475.sgo` | `b3cd02becd88f0fe23e3880dad1fa1250dd316a8da055712f9ba34005b489a47` | Not flashed |
| `3AA937087P__0475.sgo` | `0cc6cd59aba65f257299bb78f5b3b38a7b8715e5eca692eb249781b01d47992f` | Not flashed |
| `3AA937087N__0475.sgo` | `d9fe48c1d241536aa6a7e84cf0eb0f4a22fcd485d6101aeb2a8a135e6dc30fb5` | Not flashed |

The four files have the same code. They are different only in 4 ident bytes, which the patch does not touch.

> **CAUTION:** DO NOT FLASH SW 0475 ONTO A BCM WITH HARDWARE 413 OR 421. VW MADE A DIFFERENT SOFTWARE LINE FOR EACH
> HARDWARE VERSION.

## Usage

The tool needs Python 3.8 or newer. You do not need to install other packages.

```
python j519_patcher.py list
python j519_patcher.py check 3AA937087R__0475.sgo
python j519_patcher.py apply 3AA937087R__0475.sgo rain-close-fix
python j519_patcher.py diff  3AA937087R__0475.sgo 3AA937087R__0475_RCFIX.sgo
```

`apply` writes `3AA937087R__0475_RCFIX.sgo` in the folder of the input file. Use `-o <file>` to write a different
file. Use `-n` to check and write no file. The tool does these steps:

1. It calculates the SHA-256 hash of the SGO. If the file is not one of the four stock files, it stops.
2. It checks the file checksum, the block checksum and the application checksum.
3. It checks the bytes that the patch replaces, and writes the new bytes (281 bytes in 5 places).
4. It calculates the application checksum at `0x601C` again. Without the correct value, the BCM stays in the
   bootloader after the flash.
5. It calculates the block checksum and the file checksum, and reads the file back. Only the patched bytes and the
   checksums can be different.
6. It compares the result with the known output hash for your stock file.

The assembly source of the patch is in [`src/`](src). Run the tests with `python -m unittest discover tests`. Set
`J519_SGO` to a stock SGO to also test the real file.

## Flashing

> **WARNING:** THE BCM CONTROLS THE LIGHTS, THE WIPERS AND THE LOCKS. DO NOT FLASH IT WHILE YOU DRIVE. CONNECT A
> BATTERY CHARGER BEFORE YOU FLASH. A FLASH OF THE BCM TAKES SEVERAL MINUTES.

> **CAUTION:** KEEP YOUR STOCK SGO. IF YOU FLASH IT AGAIN, THE BCM GOES BACK TO THE STOCK FIRMWARE.

1. Read the BCM coding and the adaptations, and save them.
2. Flash the new SGO onto address 09 as a usual BCM update. The tested file was flashed with ODIS.
3. Switch the ignition off and on. Read the fault memory of all modules, and erase the faults that the flash caused.
4. Make sure that the coding is the same as before.

The SGO does not write the bootloader. A BCM with a bad application still accepts the stock SGO.

The patch keeps VW's part number and software version, so VCDS still shows `0475`.

## What you notice

- After a parked rain close, at the first ignition on: the rain sensor is off for about 1.1 s, then it starts again
  as after a long park (about 3 s). No fault is stored. At all other ignition ons, nothing changes.
- With the ignition off, the BCM sends the stalk's auto position to the sensor. The sensor now sees auto go from off
  to on at each ignition on, as with a B6 BCM.
- Rain closing works as before.

## Not supported

- Software versions other than 0475, and BCM hardware other than 422.
- The `5Q0 955 559` rain sensor (MQB frame set). It does not show the fault, and the patch was not tested with it.
- Programmer dumps. Use the SGO.

## Disclaimer

These patches are research. There is no warranty, and you flash at your own risk. A defective flash can make the
BCM unusable until you flash it again. Make sure that the result is legal in your country. This project has no
connection with Volkswagen AG.

## License

MIT, see [LICENSE](LICENSE). Contributions, logs and corrections are welcome. Open an issue.
