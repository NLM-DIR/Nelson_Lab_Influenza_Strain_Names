"""Minimal Flask API for generating and decoding influenza strain names.

Run from the project root (with the venv active and the package installed):

    flask --app flask_api.app run --debug

Endpoints:
    POST /generate   JSON body -> {"strain_name": "..."}
    POST /decode     {"strain_name": "..."} -> decoded metadata
    GET  /decode?strain_name=...             (same, for quick browser tests)
"""

import requests
from flask import jsonify, request

from flask_api import create_app
from strain_generator.main import assemble_strain_name
from strain_generator.strain_reader import decode_strain_name
from strain_generator.tools.utils import HUMAN_SCIENTIFIC_NAME, parse_year

app = create_app()

REQUIRED_FIELDS = ("virus_type", "location", "country", "sequence", "year")


def error(message, status=400):
    return jsonify({"error": message}), status


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


def truthy(value):
    """JSON booleans pass through; query strings like 'true'/'1' count as True."""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


@app.route("/generate", methods=["GET", "POST"])
def generate():
    if request.method == "GET":
        data = request.args.to_dict()
        if data.get("isolate_version"):
            try:
                data["isolate_version"] = int(data["isolate_version"])
            except ValueError:
                return error("isolate_version must be an integer")
    else:
        data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("request body must be a JSON object")

    missing = [f for f in REQUIRED_FIELDS if data.get(f) in (None, "")]
    human = truthy(data.get("human"))
    if not human and not data.get("host"):
        missing.append("host (or set human: true)")
    if missing:
        return error(f"missing required field(s): {', '.join(missing)}")

    try:
        year = parse_year(str(data["year"]), "year")
        strain_name = assemble_strain_name(
            virus_type=data["virus_type"],
            host=HUMAN_SCIENTIFIC_NAME if human else data["host"],
            location=data["location"],
            country=data["country"],
            sequence=str(data["sequence"]),
            year=year,
            isolate_version=data.get("isolate_version"),
            lab_passage=truthy(data.get("lab_passage")),
            reverse_genetics=truthy(data.get("reverse_genetics")),
            subtype=data.get("subtype"),
            uli=data.get("uli"),
            host_origin=data.get("host_origin"),
        )
    except ValueError as exc:
        return error(str(exc))
    except requests.RequestException as exc:
        return error(f"external lookup service unreachable: {exc}", 502)

    return jsonify({"strain_name": strain_name})


@app.route("/decode", methods=["GET", "POST"])
def decode():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        name = data.get("strain_name")
    else:
        name = request.args.get("strain_name")

    if not name:
        return error("missing required field: strain_name")

    try:
        with requests.Session() as session:
            result = decode_strain_name(name, session=session)
    except ValueError as exc:
        return error(f"malformed strain name: {exc}")
    except requests.RequestException as exc:
        return error(f"taxonomy lookup failed: {exc}", 502)

    return jsonify(result)