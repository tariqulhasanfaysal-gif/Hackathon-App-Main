import pymysql
from flask import Blueprint, request, jsonify, session
from db import get_db

teams_bp = Blueprint("teams", __name__)


@teams_bp.route("/api/teams", methods=["GET"])
def get_teams():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT team_id, name FROM `Team` ORDER BY team_id ASC")
            rows = cur.fetchall()
        return jsonify(rows), 200
    finally:
        conn.close()


@teams_bp.route("/api/teams", methods=["POST"])
def create_team():
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401
    if session.get("role") != "participant":
        return jsonify({"error": "Only Participants can create teams"}), 403

    data = request.get_json() or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "Team name is required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT team_id FROM `Participant` WHERE user_id = %s FOR UPDATE",
                (session["user_id"],),
            )
            participant = cur.fetchone()
            if not participant:
                return jsonify({"error": "Participant profile not found"}), 404
            if participant["team_id"] is not None:
                return jsonify({"error": "You are already in a team"}), 409

            cur.execute("INSERT INTO `Team` (name) VALUES (%s)", (name,))
            team_id = cur.lastrowid

            cur.execute(
                "UPDATE `Participant` SET team_id = %s, team_role = 'LEAD' WHERE user_id = %s",
                (team_id, session["user_id"]),
            )
        conn.commit()
        return jsonify({
            "message": "Team created",
            "team_id": team_id,
            "name": name,
            "team_role": "LEAD",
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Team name already exists"}), 409
    finally:
        conn.close()


@teams_bp.route("/api/teams/<int:team_id>/join", methods=["POST"])
def join_team(team_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401
    if session.get("role") != "participant":
        return jsonify({"error": "Only Participants can join teams"}), 403

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT team_id, name FROM `Team` WHERE team_id = %s", (team_id,))
            team = cur.fetchone()
            if not team:
                return jsonify({"error": "Team not found"}), 404

            cur.execute(
                "SELECT team_id FROM `Participant` WHERE user_id = %s",
                (session["user_id"],),
            )
            participant = cur.fetchone()
            if not participant:
                return jsonify({"error": "Participant profile not found"}), 404

            if participant["team_id"] == team_id:
                return jsonify({
                    "message": "Already in this team",
                    "team_id": team["team_id"],
                    "name": team["name"],
                }), 200

            cur.execute(
                "UPDATE `Participant` SET team_id = %s, team_role = 'MEMBER' WHERE user_id = %s",
                (team_id, session["user_id"]),
            )
        conn.commit()
        return jsonify({
            "message": "Joined team",
            "team_id": team["team_id"],
            "name": team["name"],
        }), 200
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()