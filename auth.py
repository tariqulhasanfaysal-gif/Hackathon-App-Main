import pymysql
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from db import get_db

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "Participant").strip()

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email, and password are required"}), 400

    if role not in ("Participant", "Organizer"):
        return jsonify({"error": "You can only register as a Participant or Organizer"}), 403

    phone_number = data.get("phone_number", "").strip()
    institution = data.get("institution", "").strip()
    if role == "Participant" and (not phone_number or not institution):
        return jsonify({"error": "Phone number and institution are required"}), 400

    pw_hash = generate_password_hash(password)

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `User` (full_name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                (full_name, email, pw_hash, role),
            )
            new_user_id = cur.lastrowid

            if role == "Participant":
                cur.execute(
                    "INSERT INTO `Participant` (user_id, phone_number, institution) VALUES (%s, %s, %s)",
                    (new_user_id, phone_number, institution),
                )
            elif role == "Organizer":
                department = data.get("department", "").strip() or None
                cur.execute(
                    "INSERT INTO `Organizer` (user_id, department) VALUES (%s, %s)",
                    (new_user_id, department),
                )

        conn.commit()
        return jsonify({
            "message": "Registration successful",
            "user_id": new_user_id,
            "role": role,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Email or phone number already exists"}), 409
    finally:
        conn.close()


@auth_bp.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    u.id,
                    u.email,
                    u.full_name,
                    u.password_hash,
                    u.role,
                    p.team_id,
                    p.team_role,
                    COALESCE(j.judge_id, v.volunteer_id, a.admin_id) AS role_code
                FROM `User` u
                LEFT JOIN `Participant` p ON u.id = p.user_id
                LEFT JOIN `Judge` j ON u.id = j.user_id
                LEFT JOIN `Volunteer` v ON u.id = v.user_id
                LEFT JOIN `Admin` a ON u.id = a.user_id
                WHERE u.email = %s
                """,
                (email,),
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password"}), 401

    session.clear()
    session["user_id"] = user["id"]
    session["email"] = user["email"]
    session["full_name"] = user["full_name"]
    session["role"] = user["role"].lower()  # matches Nidhi's lowercase ROLES keys
    session["role_code"] = user["role_code"]

    return jsonify({
        "message": "Login successful",
        "user_id": user["id"],
        "full_name": user["full_name"],
        "role": user["role"],               # Title Case for index.html
        "team_id": user["team_id"],
        "team_role": user["team_role"],
    }), 200


@auth_bp.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out"}), 200


@auth_bp.route("/api/me", methods=["GET"])
def me():
    if "user_id" not in session:
        return jsonify({"logged_in": False}), 200

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.full_name, u.role, p.team_id, p.team_role
                FROM `User` u
                LEFT JOIN `Participant` p ON u.id = p.user_id
                WHERE u.id = %s
                """,
                (session["user_id"],),
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user:
        session.clear()
        return jsonify({"logged_in": False}), 200

    return jsonify({
        "logged_in": True,
        "user_id": user["id"],
        "full_name": user["full_name"],
        "role": user["role"],
        "team_id": user["team_id"],
        "team_role": user["team_role"],
    }), 200