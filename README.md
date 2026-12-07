QR Photo Consistency Validator

Cara paling gampang (dua perintah saja):

    python3 buat.py foto.jpg              # pic jadi QR (foto.qr.png + foto.qr.txt)
    python3 cek.py foto.jpg foto.qr.png   # ASLI / PALSU / MERAGUKAN

`buat.py` bikin QR V2 yang ditandatangani, `cek.py` ngecek gambar +
QR (file atau URL, V1/V2 otomatis). Detailnya di QR_GUIDE.md.
File-file lama (make_qr, sign_qr, verify_image, verify_signed)
tetap bisa dipakai.

A lightweight Python validator that checks logical consistency between QR metadata and the visual context of a photograph.

The validator compares dominant HEX color codes, road visibility, Object + Modifier weather codes, calendar dates, and plausible shooting-hour ranges, including time windows that cross midnight.

«Important: This tool validates logical consistency between QR metadata and photo conditions. It does not verify image authenticity or detect sophisticated photo manipulation.»

---

1. QR Format (V0)

With the default "HEX_COUNT = 3", the QR payload contains exactly 8 fields, separated by the "|" character.

Payload Structure

<device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Example

SmGHf|#0F0D0C|#B5622A|#485655|R1|DRK|02122026|2045

Field Specification

Field| Description
"device_code"| Must exist in "DEVICE_MAP"
"hex_1..hex_3"| Dominant photo colors in "#RRGGBB" format
"R1 / R0"| Road visible / road not visible
"weather"| Object + Modifier weather code
"DDMMYYYY"| Valid calendar date
"HHMM"| 24-hour time format

---

2. Key Features

- Configurable HEX slots: "HEX_COUNT" controls the number of color fields. The default is 3.
- Independent color matching: Each HEX value is matched against the remaining photo color pool. A failed color slot does not automatically invalidate the other slots.
- HSV color classification: Uses Python's built-in "colorsys" module to classify colors into eight categories.
- Object + Modifier weather system: Weather codes combine a base condition with an optional modifier. For example, "DRK" + "R" (room) produces "DRKR".
- Indoor weather exemption: Codes listed in "INDOOR_WEATHER", such as "DRKR", bypass the outdoor hour-window validation.
- Midnight-crossing hour ranges: Supports time windows such as "(18, 5)", representing 18:00 through 05:59.
- Per-field validation: Each metadata field is evaluated independently. Failed fields are reported as ""null"" in the result details.

---

3. Color Classification

The validator converts RGB values into HSV-based color classifications.

Code| Color| Classification Rule
"K"| Black| Largest RGB channel is below 50
"W"| White| All channels are at least 200 and nearly equal
"X"| Gray| RGB channel spread is below 20
"O"| Orange| Hue between 12° and 45°, with sufficient saturation
"Y"| Yellow| Hue between 45° and 70°, with sufficient saturation
"R"| Red| Red is the strongest channel
"G"| Green| Green is the strongest channel
"B"| Blue| Blue is the strongest channel

Additional rules:

- RGB ties in the dominant-channel classification return ""null"".
- All classification thresholds are heuristic.
- Threshold values are configurable at the top of "validator_qr.py".

---

4. Weather Classification

Weather metadata uses an Object + Modifier code structure.

Category| Code| Description
Bright / Warm| "CLR"| Clear
Bright / Warm| "SP"| Scorching heat
Dark / Night / Indoor| "DRK"| Dark
Dark / Night / Indoor| "DRKR"| Dark indoor (room)
Dark / Night / Indoor| "DRKN"| Night rain
Dark / Night / Indoor| "DRKTM"| Night thunderstorm
Cloudy / Foggy| "CLD"| Cloudy
Cloudy / Foggy| "CLDB"| Heavy overcast
Cloudy / Foggy| "CLFG"| Foggy
Cloudy / Foggy| "SK"| Dense smoke (thicker than fog)
Rain & Wind| "RN"| Rain
Rain & Wind| "RNZ"| Drizzle
Rain & Wind| "RNYX"| Windy rain
Rain & Wind| "RNZX"| Rainstorm
Rain & Wind| "RNWT"| Rain and snow
Extreme / Other| "RVC"| Volcanic ash rain
Extreme / Other| "RFRN"| Acid rain
Extreme / Other| "STM"| Thunderstorm
Extreme / Other| "WT"| Snow

---

5. Installation & Usage

Requirements:

- Python 3.9+
- No third-party dependencies
- Python standard library only

Run Built-in Tests

python validator_qr.py

Example Integration

Create a file named "run_check.py" in the same directory as "validator_qr.py".

from validator_qr import check_qr_photo


def main() -> None:
    qr_string = (
        "SmGHf|#0F0D0C|#B5622A|#485655|"
        "R1|DRK|02122026|2045"
    )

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

Expected Output

Consistent: True
Label: CONSISTENT
Details: {
    'device': 'SmGHf',
    'hex_1': 'K',
    'hex_2': 'O',
    'hex_3': 'X',
    'road': 'R1',
    'weather': 'DRK',
    'date': '02122026',
    'timestamp': '2045'
}

---

6. API Reference

"check_qr_photo()"

Main validation function.

Parameter| Description
"qr_raw"| Raw QR payload string
"photo_rgb"| Exactly "HEX_COUNT" photo color codes, in any order
"photo_weather"| Weather code obtained from photo analysis
"photo_lighting"| Lighting classification: "BRIGHT", "DIM", or "DARK"
"photo_road"| "True", "False", or "None" to skip road validation
"photo_hour_range"| Plausible shooting-hour range, such as "(6, 17)" or "(18, 5)"

Validation behavior:

- "photo_rgb" must contain exactly "HEX_COUNT" entries.
- An incorrect number of color entries raises "ValueError".
- "photo_road=None" skips road visibility validation.
- Indoor weather codes configured in "INDOOR_WEATHER" bypass the outdoor hour-window check.
- Hour ranges support midnight crossing.

---

7. The validator returns a result containing the overall consistency status, a label, and field-level details.

Label Meaning
CONSISTENT All required fields match
DATA_ANOMALY At least one field is reported as "null"
MALFORMED_FORMAT Incorrect QR field count
The "detail" output identifies which metadata fields passed or failed validation.

The detail output identifies which metadata fields passed or failed validation.

---

8. Known Limitations

1. No cryptographic protection: QR payloads are plain text. Anyone familiar with the format can generate metadata that matches an edited photograph.
2. No image authenticity verification: The validator does not detect image manipulation, synthetic images, or forged metadata.
3. Categorical color matching: Colors are compared by classification code rather than actual RGB or perceptual color distance.
4. Heuristic classification: Color thresholds and weather/lighting rules require calibration against real-world photographs.
5. External photo analysis required: Inputs such as "photo_rgb", "photo_weather", "photo_lighting", and "photo_road" must be supplied by an external image-analysis process. This script does not analyze image files directly.

---

9. Versioning

V0 — Baseline Reference Implementation

V0 is the baseline reference implementation.

Locked specifications:

- 8-field QR payload format.
- Default "HEX_COUNT = 3".
- HSV-based color classification.
- Independent per-HEX pool matching.
- Object + Modifier weather-code structure.
- Indoor weather exemption.
- Midnight-crossing hour-range validation.
- Per-field anomaly reporting.

Future versions may extend the validation architecture while maintaining compatibility with the V0 baseline where applicable.

---

Project Status: V0 — Baseline Specification

Language: Python 3.9+

Dependencies: Python Standard Library Only
