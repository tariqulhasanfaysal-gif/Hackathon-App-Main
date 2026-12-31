from flask import Blueprint, request, jsonify, session
from db import get_db

incidents_bp = Blueprint("incidents", __name__)


def _can_view_all_incidents(cur, user_id):
    for table in ("Admin", "Organizer", "Volunteer"):
        cur.execute(f"SELECT user_id FROM `{table}` WHERE user_id = %s", (user_id,))
        if cur.fetchone():
            return True
    return False


def _is_admin(cur, user_id):
    cur.execute("SELECT user_id FROM `Admin` WHERE user_id = %s", (user_id,))
    return cur.fetchone() is not None


@incidents_bp.route("/api/incidents", methods=["GET"])
def get_incidents():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if _can_view_all_incidents(cur, session["user_id"]):
                cur.execute(
                    """
                    SELECT i.incident_id, i.severity, i.reported_by,
                           u.full_name AS reporter_name, u.role AS reporter_role
                    FROM `Incident` i
                    JOIN `User` u ON i.reported_by = u.id
                    ORDER BY i.incident_id DESC
                    """
                )
            else:
                cur.execute(
                    """
                    SELECT i.incident_id, i.severity, i.reported_by,
                           u.full_name AS reporter_name, u.role AS reporter_role
                    FROM `Incident` i
                    JOIN `User` u ON i.reported_by = u.id
                    WHERE i.reported_by = %s
                    ORDER BY i.incident_id DESC
                    """,
                    (session["user_id"],),
                )
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@incidents_bp.route("/api/incidents", methods=["POST"])
def report_incident():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    severity = str(data.get("severity", "")).strip()
    if not severity or len(severity) > 30:
        return jsonify({"error": "severity is required (e.g., Low, Medium, High, Critical)"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `Incident` (severity, reported_by) VALUES (%s, %s)",
                (severity, session["user_id"]),
            )
            incident_id = cur.lastrowid
        conn.commit()
        return jsonify({
            "message": "Incident reported",
            "incident_id": incident_id,
            "severity": severity,
        }), 201
    finally:
        conn.close()


@incidents_bp.route("/api/incidents/<int:incident_id>", methods=["DELETE"])
def delete_incident(incident_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_admin(cur, session["user_id"]):
                return jsonify({"error": "Only admins can delete incidents"}), 403

            cur.execute("DELETE FROM `Incident` WHERE incident_id = %s", (incident_id,))
            if cur.rowcount == 0:
                return jsonify({"error": "Incident not found"}), 404
        conn.commit()
        return jsonify({"message": "Incident deleted"}), 200
    finally:
        conn.close()