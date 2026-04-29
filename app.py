import os
import re
import pandas as pd
import zipfile
from flask import Flask, render_template, request, send_file
from werkzeug.utils import secure_filename

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "output"
ZIP_FILE = "all_results.zip"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)


# -------------------------
# NORMALIZE ID (0449 → 449)
# -------------------------
def get_station_id(filename):
    match = re.search(r"\d{3,4}", filename)
    if match:
        return str(int(match.group()))
    return None


# -------------------------
# READ SEBA (TXT)
# -------------------------
def read_txt(path):
    data = []

    with open(path, "r") as f:
        lines = f.readlines()[3:]  # skip header

        for line in lines:
            parts = re.split(r"\s+", line.strip())
            if len(parts) >= 3:
                dt = f"{parts[0]} {parts[1]}"
                val = float(parts[2])
                data.append([dt, val])

    df = pd.DataFrame(data, columns=["datetime", "value"])
    df["datetime"] = pd.to_datetime(df["datetime"], format="%d.%m.%Y %H:%M:%S")
    return df


# -------------------------
# READ TSS (CSV)
# -------------------------
def read_csv(path):
    df = pd.read_csv(path)
    df["datetime"] = pd.to_datetime(df["dateTime"], errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df[["datetime", "value"]].dropna()


# -------------------------
# CORE PROCESSING
# -------------------------
def process(seba_map, tss_map):
    results = []

    for sid, txt_path in seba_map.items():

        if sid not in tss_map:
            continue

        csv_path = tss_map[sid]

        try:
            df_txt = read_txt(txt_path)
            df_csv = read_csv(csv_path)

            merged = df_txt.merge(
                df_csv,
                on=["datetime", "value"],
                how="left",
                indicator=True
            )

            missing = merged[merged["_merge"] == "left_only"][["datetime", "value"]]

            if missing.empty:
                continue

            missing["datetime"] = missing["datetime"].dt.strftime("%Y-%m-%d %H:%M:%S")

            out_file = f"{sid}_missing_data.csv"
            out_path = os.path.join(OUTPUT_FOLDER, out_file)

            missing.to_csv(out_path, index=False)

            results.append(out_file)

        except Exception as e:
            print(f"Error processing {sid}: {e}")

    # create ZIP of all outputs
    with zipfile.ZipFile(ZIP_FILE, "w") as zipf:
        for f in results:
            zipf.write(os.path.join(OUTPUT_FOLDER, f), f)

    return results


# -------------------------
# MAIN ROUTE
# -------------------------
@app.route("/", methods=["GET", "POST"])
def index():
    results = []

    if request.method == "POST":

        seba_files = request.files.getlist("seba_files")
        tss_files = request.files.getlist("tss_files")
        zip_file = request.files.get("zip_file")

        seba_map = {}
        tss_map = {}

        # -------------------------
        # CASE 1: ZIP MODE
        # -------------------------
        if zip_file and zip_file.filename:

            zip_path = os.path.join(UPLOAD_FOLDER, zip_file.filename)
            zip_file.save(zip_path)

            extract_path = os.path.join(UPLOAD_FOLDER, "extracted")
            os.makedirs(extract_path, exist_ok=True)

            with zipfile.ZipFile(zip_path, "r") as zip_ref:
                zip_ref.extractall(extract_path)

            for root, _, files in os.walk(extract_path):
                for file in files:
                    full_path = os.path.join(root, file)
                    sid = get_station_id(file)

                    if not sid:
                        continue

                    if file.endswith(".txt"):
                        seba_map[sid] = full_path
                    elif file.endswith(".csv"):
                        tss_map[sid] = full_path

        # -------------------------
        # CASE 2: MANUAL MULTI-UPLOAD
        # -------------------------
        else:

            # SEBA files
            for f in seba_files:
                if f.filename:
                    path = os.path.join(UPLOAD_FOLDER, secure_filename(f.filename))
                    f.save(path)

                    sid = get_station_id(f.filename)
                    if sid:
                        seba_map[sid] = path

            # TSS files
            for f in tss_files:
                if f.filename:
                    path = os.path.join(UPLOAD_FOLDER, secure_filename(f.filename))
                    f.save(path)

                    sid = get_station_id(f.filename)
                    if sid:
                        tss_map[sid] = path

        results = process(seba_map, tss_map)

    return render_template("index.html", files=results)


# -------------------------
# DOWNLOAD SINGLE FILE
# -------------------------
@app.route("/download/<filename>")
def download(filename):
    return send_file(os.path.join(OUTPUT_FOLDER, filename), as_attachment=True)


# -------------------------
# DOWNLOAD ZIP
# -------------------------
@app.route("/download-zip")
def download_zip():
    return send_file(ZIP_FILE, as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)