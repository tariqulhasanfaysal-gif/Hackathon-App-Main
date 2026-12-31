import pymysql
from flask import Blueprint, request, jsonify, session
from db import get_db

projects_bp = Blueprint("projects", __name__)


@projects_bp.route("/api/projects", methods=["GET"])
def get_projects():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.project_id, p.title, p.team_id, t.name AS team_name
                FROM `Project` p
                JOIN `Team` t ON p.team_id = t.team_id
                ORDER BY p.project_id ASC
                """
            )
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@projects_bp.route("/api/projects", methods=["POST"])
def create_project():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401
    if session.get("role") != "participant":
        return jsonify({"error": "Only Participants can create projects"}), 403

    data = request.get_json() or {}
    title = data.get("title", "").strip()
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
                "INSERT INTO `Project` (title, team_id) VALUES (%s, %s)",
                (title, team_id),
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
        return jsonify({"error": "Your team already has a project"}), 409
    finally:
        conn.close()