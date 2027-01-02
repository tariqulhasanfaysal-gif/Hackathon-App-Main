import pymysql
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash
from db import get_db

organizer_bp = Blueprint("organizer", __name__)


@organizer_bp.route("/api/organizer/users", methods=["POST"])
def organizer_create_user():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401
    if session.get("role") != "organizer":
        return jsonify({"error": "Organizer access required"}), 403

    data = request.get_json() or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "").strip()

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email, and password are required"}), 400

    if role not in ("Judge", "Volunteer"):
        return jsonify({"error": "Organizers can only create Judge or Volunteer accounts"}), 400

    pw_hash = generate_password_hash(password, method="pbkdf2:sha256")

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `User` (full_name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                (full_name, email, pw_hash, role),
            )
            new_user_id = cur.lastrowid

            if role == "Judge":
                judge_id = data.get("judge_id", "").strip() or None
                qualification = data.get("qualification", "").strip() or None
                cur.execute(
                    "INSERT INTO `Judge` (user_id, judge_id, qualification) VALUES (%s, %s, %s)",
                    (new_user_id, judge_id, qualification),
                )
            elif role == "Volunteer":
                volunteer_id = data.get("volunteer_id", "").strip() or None
                cur.execute(
                    "INSERT INTO `Volunteer` (user_id, volunteer_id) VALUES (%s, %s)",
                    (new_user_id, volunteer_id),
                )

        conn.commit()
        return jsonify({
            "message": f"{role} account created",
            "user_id": new_user_id,
            "role": role,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Email, judge ID, or volunteer ID already exists"}), 409
    finally:
        conn.close()
@organizer_bp.route("/api/organizer/directory", methods=["GET"])
def organizer_directory():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401
    if session.get("role") != "organizer":
        return jsonify({"error": "Organizer access required"}), 403

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT j.user_id, u.full_name, u.email, j.judge_id, j.qualification
                FROM `Judge` j
                JOIN `User` u ON j.user_id = u.id
                ORDER BY u.full_name ASC
                """
            )
            judges = cur.fetchall()

            cur.execute(
                """
                SELECT v.user_id, u.full_name, u.email, v.volunteer_id
                FROM `Volunteer` v
                JOIN `User` u ON v.user_id = u.id
                ORDER BY u.full_name ASC
                """
            )
            volunteers = cur.fetchall()

            cur.execute(
                """
                SELECT p.user_id, u.full_name, u.email, p.institution, t.name AS team_name
                FROM `Participant` p
                JOIN `User` u ON p.user_id = u.id
                LEFT JOIN `Team` t ON p.team_id = t.team_id
                ORDER BY u.full_name ASC
                """
            )
            participants = cur.fetchall()

        return jsonify({
            "judges": judges,
            "volunteers": volunteers,
            "participants": participants,
        }), 200
    finally:
        conn.close()