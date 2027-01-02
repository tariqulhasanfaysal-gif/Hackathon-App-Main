import pymysql
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash
from db import get_db

admin_bp = Blueprint("admin", __name__)


def _is_admin(cur, user_id):
    cur.execute("SELECT user_id FROM `Admin` WHERE user_id = %s", (user_id,))
    return cur.fetchone() is not None


@admin_bp.route("/api/admin/users", methods=["POST"])
def create_admin():
    data = request.get_json() or {}
    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    admin_id = str(data.get("admin_id", "")).strip() or None

    if not full_name or not email or not password:
        return jsonify({"error": "full_name, email, and password are required"}), 400
    if admin_id and len(admin_id) > 30:
        return jsonify({"error": "admin_id must be 30 characters or fewer"}), 400

    pw_hash = generate_password_hash(password, method="pbkdf2:sha256")

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM `Admin`")
            has_admins = cur.fetchone()["cnt"] > 0

            if has_admins:
                if "user_id" not in session:
                    return jsonify({"error": "Login required"}), 401
                if not _is_admin(cur, session["user_id"]):
                    return jsonify({"error": "Admin access required"}), 403

            cur.execute(
                "INSERT INTO `User` (full_name, email, password_hash, role) VALUES (%s, %s, %s, 'Admin')",
                (full_name, email, pw_hash),
            )
            new_user_id = cur.lastrowid
            cur.execute(
                "INSERT INTO `Admin` (user_id, admin_id) VALUES (%s, %s)",
                (new_user_id, admin_id),
            )
        conn.commit()
        return jsonify({
            "message": "Admin account created",
            "user_id": new_user_id,
            "admin_id": admin_id,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Email or admin_id already exists"}), 409
    finally:
        conn.close()


@admin_bp.route("/api/admin/overview", methods=["GET"])
def admin_overview():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_admin(cur, session["user_id"]):
                return jsonify({"error": "Admin access required"}), 403

            counts = {}
            for key, table in (
                ("users", "User"),
                ("teams", "Team"),
                ("projects", "Project"),
                ("submissions", "Submission"),
                ("incidents", "Incident"),
            ):
                cur.execute(f"SELECT COUNT(*) AS cnt FROM `{table}`")
                counts[key] = cur.fetchone()["cnt"]

            cur.execute(
                """
                SELECT u.id, u.full_name, u.email, u.role,
                       COALESCE(a.admin_id, j.judge_id, v.volunteer_id) AS role_code
                FROM `User` u
                LEFT JOIN `Admin` a ON u.id = a.user_id
                LEFT JOIN `Judge` j ON u.id = j.user_id
                LEFT JOIN `Volunteer` v ON u.id = v.user_id
                ORDER BY u.id ASC
                """
            )
            users = cur.fetchall()

            cur.execute(
                """
                SELECT i.incident_id, i.severity, u.full_name AS reported_by
                FROM `Incident` i
                JOIN `User` u ON i.reported_by = u.id
                ORDER BY i.incident_id DESC
                """
            )
            incidents = cur.fetchall()

        return jsonify({
            "counts": counts,
            "users": users,
            "incidents": incidents,
        }), 200
    finally:
        conn.close()


@admin_bp.route("/api/admin/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    if user_id == session["user_id"]:
        return jsonify({"error": "You cannot delete your own account"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _is_admin(cur, session["user_id"]):
                return jsonify({"error": "Admin access required"}), 403

            cur.execute("DELETE FROM `User` WHERE id = %s", (user_id,))
            if cur.rowcount == 0:
                return jsonify({"error": "User not found"}), 404
        conn.commit()
        return jsonify({"message": "User deleted"}), 200
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({
            "error": "Cannot delete user because other records (incidents, bookings, sessions, or finance) reference them"
        }), 409
    finally:
        conn.close()