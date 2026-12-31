import pymysql
from flask import Blueprint, request, jsonify, session
from db import get_db

shifts_bp = Blueprint("shifts", __name__)


def _is_organizer(cur, user_id):
    cur.execute("SELECT user_id FROM `Organizer` WHERE user_id = %s", (user_id,))
    return cur.fetchone() is not None


def _is_volunteer(cur, user_id):
    cur.execute("SELECT user_id FROM `Volunteer` WHERE user_id = %s", (user_id,))
    return cur.fetchone() is not None


@shifts_bp.route("/api/shifts", methods=["GET"])
def get_shifts():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    vs.shift_id,
                    vs.capacity,
                    COUNT(w.volunteer_id) AS assigned_count,
                    GROUP_CONCAT(u.full_name ORDER BY u.full_name SEPARATOR ', ') AS volunteers
                FROM `Volunteer_Shift` vs
                LEFT JOIN `Works` w ON vs.shift_id = w.shift_id
                LEFT JOIN `User` u ON w.volunteer_id = u.id
                GROUP BY vs.shift_id, vs.capacity
                ORDER BY vs.shift_id ASC
                """
            )
            rows = cur.fetchall()
            for r in rows:
                r["spots_left"] = max(0, r["capacity"] - r["assigned_count"])
        return jsonify(rows), 200
    finally:
        conn.close()


@shifts_bp.route("/api/shifts", methods=["POST"])
def create_shift():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    try:
        capacity = int(data.get("capacity"))
    except (TypeError, ValueError):
        return jsonify({"error": "capacity must be a positive whole number"}), 400

    if capacity <= 0:
        return jsonify({"error": "capacity must be greater than 0"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only organizers can create shifts"}), 403

            cur.execute("INSERT INTO `Volunteer_Shift` (capacity) VALUES (%s)", (capacity,))
            shift_id = cur.lastrowid
        conn.commit()
        return jsonify({
            "message": "Shift created",
            "shift_id": shift_id,
            "capacity": capacity,
        }), 201
    finally:
        conn.close()


@shifts_bp.route("/api/shifts/<int:shift_id>/assign", methods=["POST"])
def assign_shift(shift_id):
    """Volunteer joins themselves, or Organizer assigns a specific volunteer_id."""
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    conn = get_db()
    try:
        with conn.cursor() as cur:
            if _is_organizer(cur, session["user_id"]) and data.get("volunteer_id") is not None:
                try:
                    volunteer_id = int(data.get("volunteer_id"))
                except (TypeError, ValueError):
                    return jsonify({"error": "Valid volunteer_id is required"}), 400
            elif _is_volunteer(cur, session["user_id"]):
                volunteer_id = session["user_id"]
            else:
                return jsonify({"error": "Only volunteers can join or organizers can assign shifts"}), 403

            if not _is_volunteer(cur, volunteer_id):
                return jsonify({"error": "Volunteer not found"}), 404

            cur.execute(
                "SELECT shift_id, capacity FROM `Volunteer_Shift` WHERE shift_id = %s FOR UPDATE",
                (shift_id,),
            )
            shift = cur.fetchone()
            if not shift:
                return jsonify({"error": "Shift not found"}), 404

            cur.execute("SELECT COUNT(*) AS cnt FROM `Works` WHERE shift_id = %s", (shift_id,))
            if cur.fetchone()["cnt"] >= shift["capacity"]:
                return jsonify({"error": "Shift is already at full capacity"}), 409

            cur.execute(
                "INSERT INTO `Works` (shift_id, volunteer_id) VALUES (%s, %s)",
                (shift_id, volunteer_id),
            )
        conn.commit()
        return jsonify({
            "message": "Assigned to shift",
            "shift_id": shift_id,
            "volunteer_id": volunteer_id,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Volunteer is already assigned to this shift"}), 409
    finally:
        conn.close()


@shifts_bp.route("/api/shifts/<int:shift_id>/assign", methods=["DELETE"])
def unassign_shift(shift_id):
    """Volunteer leaves a shift, or Organizer removes a specific volunteer_id."""
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    conn = get_db()
    try:
        with conn.cursor() as cur:
            if _is_organizer(cur, session["user_id"]) and data.get("volunteer_id") is not None:
                try:
                    volunteer_id = int(data.get("volunteer_id"))
                except (TypeError, ValueError):
                    return jsonify({"error": "Valid volunteer_id is required"}), 400
            elif _is_volunteer(cur, session["user_id"]):
                volunteer_id = session["user_id"]
            else:
                return jsonify({"error": "Only volunteers or organizers can remove shift assignments"}), 403

            cur.execute(
                "DELETE FROM `Works` WHERE shift_id = %s AND volunteer_id = %s",
                (shift_id, volunteer_id),
            )
            if cur.rowcount == 0:
                return jsonify({"error": "Assignment not found"}), 404
        conn.commit()
        return jsonify({"message": "Removed from shift"}), 200
    finally:
        conn.close()