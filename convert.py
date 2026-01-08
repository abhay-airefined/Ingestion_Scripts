import pandas as pd

df = pd.read_excel("uk_acts_bailii.xlsx")

df.to_csv(
    "uk_acts_utf8.csv",
    index=False,
    encoding="utf-8"
)

print("✅ Converted to UTF-8 CSV")
