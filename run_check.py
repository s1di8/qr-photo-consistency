"""
Example runner script for the QR Photo Consistency Validator (V0).
"""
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
