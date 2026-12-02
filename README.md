# QR Photo Consistency Validator (V0)

A lightweight Python script using only the standard library to validate **consistency** between QR metadata and visual photo context—covering dominant HEX colors, road flags, **Object + Modifier** weather/condition codes, and midnight-crossing hour ranges.

> **Note:** This script checks logical consistency between QR metadata and photo conditions; it is not proof of image authenticity.

---

## QR Format (V0)

With the default `JUMLAH_HEX = 3` (**8 fields** total):

```text
<device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<cuaca>|<DDMMYYYY>|<HHMM>
