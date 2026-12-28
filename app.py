import os
import pymysql
from flask import Flask, request, jsonify, session, render_template
from werkzeug.security import generate_password_hash, check_password_hash
from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")


# ==========================================
# FRONTEND
# ==========================================
@app.route("/")
def home():
    return render_template("index.html")


# ==========================================
# AUTH (REGISTER, LOGIN, LOGOUT)
# ==========================================
@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "Participant").strip()

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email, and password are required"}), 400

    # Only allow self-registration for Participant or Organizer
    if role not in ("Participant", "Organizer"):
        return jsonify({"error": "You can only register as a Participant or Organizer"}), 403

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
                phone_number = data.get("phone_number", "").strip()
                institution = data.get("institution", "").strip()
                cur.execute(
                    "INSERT INTO `Participant` (user_id, phone_number, institution) VALUES (%s, %s, %s)",
                    (new_user_id, phone_number, institution),
                )
            elif role == "Organizer":
                department = data.get("department", "").strip()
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

@app.route("/api/login", methods=["POST"])
def login():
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
                SELECT u.id, u.full_name, u.password_hash, u.role, p.team_id
                FROM `User` u
                LEFT JOIN `Participant` p ON u.id = p.user_id
                WHERE u.email = %s
                """,
                (email,),
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password"}), 401

    session["user_id"] = user["id"]
    session["full_name"] = user["full_name"]
    session["role"] = user["role"]

    return jsonify({
        "message": "Login successful",
        "user_id": user["id"],
        "full_name": user["full_name"],
        "role": user["role"],
        "team_id": user["team_id"],
    }), 200


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"}), 200


# ==========================================
# TEAMS
# ==========================================
@app.route("/api/teams", methods=["GET"])
def get_teams():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT team_id, name FROM `Team` ORDER BY team_id ASC")
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@app.route("/api/teams", methods=["POST"])
def create_team():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Team name is required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO `Team` (name) VALUES (%s)", (name,))
            team_id = cur.lastrowid

            cur.execute(
                "UPDATE `Participant` SET team_id = %s WHERE user_id = %s",
                (team_id, session["user_id"]),
            )
        conn.commit()
        return jsonify({"message": "Team created", "team_id": team_id, "name": name}), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Team name already exists"}), 409
    finally:
        conn.close()


@app.route("/api/teams/<int:team_id>/join", methods=["POST"])
def join_team(team_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT team_id FROM `Team` WHERE team_id = %s", (team_id,))
            if not cur.fetchone():
                return jsonify({"error": "Team not found"}), 404

            cur.execute(
                "UPDATE `Participant` SET team_id = %s WHERE user_id = %s",
                (team_id, session["user_id"]),
            )
        conn.commit()
        return jsonify({"message": "Joined team", "team_id": team_id}), 200
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================
# PROJECTS
# ==========================================
@app.route("/api/projects", methods=["GET"])
def get_projects():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.project_id, p.title, p.description, p.team_id, t.name AS team_name
                FROM `Project` p
                JOIN `Team` t ON p.team_id = t.team_id
                ORDER BY p.project_id ASC
                """
            )
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@app.route("/api/projects", methods=["POST"])
def create_project():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    title = data.get("title", "").strip()
    description = data.get("description", "").strip()

    if not title:
        return jsonify({"error": "Project title is required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT team_id FROM `Participant` WHERE user_id = %s",
                (session["user_id"],),
            )
            row = cur.fetchone()
            if not row or not row["team_id"]:
                return jsonify({"error": "You must create or join a team before creating a project"}), 400

            team_id = row["team_id"]
            cur.execute(
                "INSERT INTO `Project` (title, description, team_id) VALUES (%s, %s, %s)",
                (title, description, team_id),
            )
            project_id = cur.lastrowid
        conn.commit()
        return jsonify({
            "message": "Project created",
            "project_id": project_id,
            "team_id": team_id,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Your team already has a project or title is taken"}), 409
    finally:
        conn.close()
# ==========================================
# ORGANIZER: ADD JUDGES & VOLUNTEERS
# ==========================================
@app.route("/api/organizer/users", methods=["POST"])
def organizer_create_user():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    if session.get("role") != "Organizer":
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

    pw_hash = generate_password_hash(password)

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `User` (full_name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
                (full_name, email, pw_hash, role),
            )
            new_user_id = cur.lastrowid

            if role == "Judge":
                organization = data.get("organization", "").strip()
                expertise = data.get("expertise", "").strip()
                cur.execute(
                    "INSERT INTO `Judge` (user_id, organization, expertise) VALUES (%s, %s, %s)",
                    (new_user_id, organization, expertise),
                )
            elif role == "Volunteer":
                volunteer_code = data.get("volunteer_code", "").strip() or None
                cur.execute(
                    "INSERT INTO `Volunteer` (user_id, volunteer_code) VALUES (%s, %s)",
                    (new_user_id, volunteer_code),
                )

        conn.commit()
        return jsonify({
            "message": f"{role} account created",
            "user_id": new_user_id,
            "role": role,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Email or volunteer code already exists"}), 409
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(debug=True)