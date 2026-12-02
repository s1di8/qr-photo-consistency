# QR Photo Consistency Validator (V0)

A lightweight Python script using only the standard library to validate **consistency** between QR metadata and visual photo context—covering dominant HEX colors, road flags, **Object + Modifier** weather/condition codes, and midnight-crossing hour ranges.

> **Note:** This script checks logical consistency between QR metadata and photo conditions; it is not proof of image authenticity.

---

## QR Format (V0)

With the default `HEX_COUNT = 3` (**8 fields** total):

```text
<device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Example :

SmGHf|#0F0D0C|#B5622A|#485655|R1|DRK|02122026|2045


Key Features in V0
Configurable Color Slots (HEX_COUNT): Supports a customizable number of HEX color fields (default 3) and uses Counter per slot so a single mismatched HEX does not invalidate the remaining slots.
HSV Color Mapping (colorsys): Classifies colors into black (K), white (W), gray (X), orange (O), yellow (Y), red (R), green (G), and blue (B).
Object + Modifier Weather Codes:
Bright / Warm: CLR (Clear), SP (Scorching / hot)
Dark / Night & Indoor: DRK (Dark), DRKR (Dark indoor / room), DRKN (Night rain), DRKTM (Night thunderstorm), etc.
Cloudy / Rain / Extreme: CLD, CLDB, CLFG, SK, RN, RNZ, RNYX, RNZX, RNWT, RVC, RFRN, STM, WT
Indoor Exemption (INDOOR_WEATHER): Indoor codes such as DRKR bypass strict outdoor time-window checks.
Midnight-Crossing Hour Ranges: Handles ranges that wrap past midnight (e.g., (18, 5) for 18:00 through 05:59).
Usage
Run the built-in quick test suite with Python 3.9+:

python validator_qr.py

Example Caller Script
Save this as run_check.py in the same directory as validator_qr.py and run python run_check.py:

from validator_qr import check_qr_photo


def main() -> None:
    qr_string = "SmGHf|#0F0D0C|#B5622A|#485655|R1|DRK|02122026|2045"

    result = check_qr_photo(
        qr_raw=qr_string,
        photo_rgb=("K", "O", "X"),
        photo_weather="DRK",
        photo_lighting="DARK",
        photo_road=True,
        photo_hour_range=(18, 5),
    )

    print("Consistent:", result["consistent"])
    print("Label:", result["label"])
    print("Details:", result["detail"])


if __name__ == "__main__":
    main()

Versioning
V0 (Baseline): Locked as the reference implementation with the 8-field format (HEX_COUNT = 3), HSV color mapping, per-slot Counter matching, and Object + Modifier weather rules.
