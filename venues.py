from datetime import datetime
import pymysql
from flask import Blueprint, request, jsonify, session
from db import get_db

venues_bp = Blueprint("venues", __name__)


def _is_organizer(cur, user_id):
    cur.execute("SELECT user_id FROM `Organizer` WHERE user_id = %s", (user_id,))
    return cur.fetchone() is not None


def _is_volunteer_or_organizer(cur, user_id):
    cur.execute("SELECT user_id FROM `Volunteer` WHERE user_id = %s", (user_id,))
    if cur.fetchone():
        return True
    return _is_organizer(cur, user_id)


def _parse_datetime(raw):
    text = str(raw or "").strip().replace("T", " ")
    if len(text) == 16:
        text += ":00"
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


# ---------- VENUE AREAS ----------
@venues_bp.route("/api/venues", methods=["GET"])
def get_venues():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT venue_id, name FROM `Venue_Area` ORDER BY name ASC")
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@venues_bp.route("/api/venues", methods=["POST"])
def create_venue():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 120:
        return jsonify({"error": "Venue name is required (max 120 chars)"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only organizers can create venues"}), 403

            cur.execute("INSERT INTO `Venue_Area` (name) VALUES (%s)", (name,))
            venue_id = cur.lastrowid
        conn.commit()
        return jsonify({"message": "Venue created", "venue_id": venue_id, "name": name}), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Venue name already exists"}), 409
    finally:
        conn.close()


# ---------- VENUE BOOKINGS ----------
@venues_bp.route("/api/bookings", methods=["GET"])
def get_bookings():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    b.booking_id,
                    b.start_at,
                    b.team_id,
                    t.name AS team_name,
                    b.venue_id,
                    v.name AS venue_name,
                    b.organizer_id,
                    u.full_name AS organizer_name
                FROM `Booking` b
                JOIN `Team` t ON b.team_id = t.team_id
                JOIN `Venue_Area` v ON b.venue_id = v.venue_id
                JOIN `User` u ON b.organizer_id = u.id
                ORDER BY b.start_at ASC
                """
            )
            rows = cur.fetchall()
            for r in rows:
                r["start_at"] = str(r["start_at"])
        return jsonify(rows), 200
    finally:
        conn.close()


@venues_bp.route("/api/bookings", methods=["POST"])
def create_booking():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    start_at = _parse_datetime(data.get("start_at"))
    try:
        team_id = int(data.get("team_id"))
        venue_id = int(data.get("venue_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid team_id and venue_id are required"}), 400

    if not start_at:
        return jsonify({"error": "start_at must be YYYY-MM-DD HH:MM (or ISO datetime-local)"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only organizers can create bookings"}), 403

            cur.execute("SELECT team_id FROM `Team` WHERE team_id = %s", (team_id,))
            if not cur.fetchone():
                return jsonify({"error": "Team not found"}), 404

            cur.execute("SELECT venue_id FROM `Venue_Area` WHERE venue_id = %s", (venue_id,))
            if not cur.fetchone():
                return jsonify({"error": "Venue not found"}), 404

            cur.execute(
                """
                INSERT INTO `Booking` (start_at, team_id, venue_id, organizer_id)
                VALUES (%s, %s, %s, %s)
                """,
                (start_at, team_id, venue_id, session["user_id"]),
            )
            booking_id = cur.lastrowid
        conn.commit()
        return jsonify({"message": "Booking created", "booking_id": booking_id}), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "This venue is already booked at that time slot"}), 409
    finally:
        conn.close()


@venues_bp.route("/api/bookings/<int:booking_id>", methods=["DELETE"])
def delete_booking(booking_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only organizers can delete bookings"}), 403

            cur.execute("DELETE FROM `Booking` WHERE booking_id = %s", (booking_id,))
            if cur.rowcount == 0:
                return jsonify({"error": "Booking not found"}), 404
        conn.commit()
        return jsonify({"message": "Booking deleted"}), 200
    finally:
        conn.close()


# ---------- VENUE CHECK-IN / CHECK-OUT (OCCUPIES) ----------
@venues_bp.route("/api/occupies", methods=["GET"])
def get_occupies():
    active_only = request.args.get("active") == "1"
    where = "WHERE o.checkout_time IS NULL " if active_only else ""

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    o.team_id,
                    t.name AS team_name,
                    o.venue_id,
                    v.name AS venue_name,
                    o.checkin_time,
                    o.checkout_time
                FROM `Occupies` o
                JOIN `Team` t ON o.team_id = t.team_id
                JOIN `Venue_Area` v ON o.venue_id = v.venue_id
                {where}ORDER BY o.checkin_time DESC
                """
            )
            rows = cur.fetchall()
            for r in rows:
                r["checkin_time"] = str(r["checkin_time"])
                r["checkout_time"] = str(r["checkout_time"]) if r["checkout_time"] else None
        return jsonify(rows), 200
    finally:
        conn.close()


@venues_bp.route("/api/occupies/checkin", methods=["POST"])
def checkin_venue():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    try:
        team_id = int(data.get("team_id"))
        venue_id = int(data.get("venue_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid team_id and venue_id are required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_volunteer_or_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only volunteers or organizers can check in teams"}), 403

            cur.execute("SELECT team_id FROM `Team` WHERE team_id = %s", (team_id,))
            if not cur.fetchone():
                return jsonify({"error": "Team not found"}), 404

            cur.execute("SELECT venue_id FROM `Venue_Area` WHERE venue_id = %s", (venue_id,))
            if not cur.fetchone():
                return jsonify({"error": "Venue not found"}), 404

            cur.execute(
                """
                SELECT checkin_time
                FROM `Occupies`
                WHERE team_id = %s AND venue_id = %s AND checkout_time IS NULL
                LIMIT 1
                """,
                (team_id, venue_id),
            )
            if cur.fetchone():
                return jsonify({"error": "Team is already checked into this venue"}), 409

            cur.execute(
                "INSERT INTO `Occupies` (team_id, venue_id, checkin_time) VALUES (%s, %s, NOW())",
                (team_id, venue_id),
            )
        conn.commit()
        return jsonify({"message": "Team checked in"}), 201
    finally:
        conn.close()


@venues_bp.route("/api/occupies/checkout", methods=["POST"])
def checkout_venue():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    try:
        team_id = int(data.get("team_id"))
        venue_id = int(data.get("venue_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid team_id and venue_id are required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_volunteer_or_organizer(cur, session["user_id"]):
                return jsonify({"error": "Only volunteers or organizers can check out teams"}), 403

            cur.execute(
                """
                UPDATE `Occupies`
                SET checkout_time = NOW()
                WHERE team_id = %s AND venue_id = %s AND checkout_time IS NULL
                """,
                (team_id, venue_id),
            )
            if cur.rowcount == 0:
                return jsonify({"error": "No active check-in found for this team and venue"}), 404
        conn.commit()
        return jsonify({"message": "Team checked out"}), 200
    finally:
        conn.close()