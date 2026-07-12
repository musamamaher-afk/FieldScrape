# app.py
import io
import csv
from urllib.parse import urlparse
from flask import Flask, request, jsonify, render_template, Response

import db
import scraper

app = Flask(__name__)


def normalize_start_url(raw):
    raw = raw.strip()
    if not raw:
        return None
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = "https://" + raw
    return raw


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/jobs", methods=["POST"])
def create_jobs():
    data = request.get_json(force=True)
    raw_urls = data.get("urls", [])
    max_pages = int(data.get("max_pages", 25))
    max_pages = max(1, min(max_pages, 200))

    created = []
    for raw in raw_urls:
        start_url = normalize_start_url(raw)
        if not start_url:
            continue
        domain = urlparse(start_url).netloc
        job_id = db.create_job(start_url, domain, max_pages)
        scraper.enqueue_job(job_id)
        created.append(job_id)

    if not created:
        return jsonify({"error": "No valid URLs provided."}), 400

    return jsonify({"job_ids": created})


@app.route("/api/jobs", methods=["GET"])
def list_jobs():
    jobs = db.list_jobs()
    for j in jobs:
        contacts = db.get_contacts(j["id"])
        j["email_count"] = len([c for c in contacts if c["type"] == "email"])
        j["phone_count"] = len([c for c in contacts if c["type"] == "phone"])
    return jsonify(jobs)


@app.route("/api/jobs/<int:job_id>")
def get_job(job_id):
    job = db.get_job(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    job["contacts"] = db.get_contacts(job_id)
    return jsonify(job)


@app.route("/api/jobs/<int:job_id>", methods=["DELETE"])
def delete_job(job_id):
    job = db.get_job(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    if job["status"] == "running":
        return jsonify({"error": "Cannot delete a running job."}), 400
    db.delete_job(job_id)
    return jsonify({"ok": True})


@app.route("/api/jobs/<int:job_id>/csv")
def download_csv(job_id):
    job = db.get_job(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    contacts = db.get_contacts(job_id)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["type", "value", "source_url"])
    for c in contacts:
        writer.writerow([c["type"], c["value"], c["source_url"]])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={job['domain']}_contacts.csv"},
    )


if __name__ == "__main__":
    db.init_db()
    scraper.start_workers(n=3)
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
