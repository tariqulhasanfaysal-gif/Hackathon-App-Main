from typing import Any, Dict, List, Optional

import pymysql
from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash

from .connection import _exists, db_cursor, generate_unique_user_id, hash_password, query_all

auth_bp = Blueprint("auth", __name__)

ROLE_TABLES = {
    "participant": "Participant",
    "organizer": "Organizer",
    "volunteer": "Volunteer",
    "judge": "Judge",
    "admin": "Admin",
}
ROLE_PK_COLUMNS = {
    "participant": "user_id",
    "organizer": "user_id",
    "volunteer": "user_id",
    "judge": "user_id",
    "admin": "user_id",
}
ROLE_ID_COLUMNS = {
    "volunteer": "volunteer_id",
    "judge": "judge_id",
    "admin": "admin_id",
}
ROLE_EXTRA_COLUMNS = {
    "participant": "r.phone_number, r.institution, r.team_id, r.team_role",
    "organizer": "r.department",
    "volunteer": "r.volunteer_id AS role_code",
    "judge": "r.judge_id AS role_code, r.qualification",
    "admin": "r.admin_id AS role_code",
}


def list_participants() -> List[Dict[str, Any]]:
    """Return all participants for hardware check-out selection."""
    return query_all(
        "SELECT u.id, u.full_name, u.email, p.phone_number, p.institution "
        "FROM `Participant` p JOIN `User` u ON u.id = p.user_id "
        "ORDER BY u.full_name ASC, u.id ASC"
    )


def find_user_by_role_and_identifier(role: str, identifier: str) -> Optional[Dict[str, Any]]:
    """Find a user belonging to `role` matching User.id, role-specific ID, or User.email."""
    if role not in ROLE_TABLES:
        return None
    raw = identifier.strip()
    if not raw:
        return None
    lower = raw.lower()
    role_id_col = ROLE_ID_COLUMNS.get(role)

    conditions = ["LOWER(u.email) = %s"]
    params: List[Any] = [lower]
    if raw.isdigit():
        conditions.append("u.id = %s")
        params.append(int(raw))
    if role_id_col:
        conditions.append(f"LOWER(r.{role_id_col}) = %s")
        params.append(lower)

    sql = (
        f"SELECT u.id, u.email, u.full_name, u.password_hash, u.role, {ROLE_EXTRA_COLUMNS[role]} "
        f"FROM `User` u INNER JOIN `{ROLE_TABLES[role]}` r ON r.{ROLE_PK_COLUMNS[role]} = u.id "
        f"WHERE ({' OR '.join(conditions)}) LIMIT 1"
    )
    with db_cursor() as cur:
        cur.execute(sql, tuple(params))
        return cur.fetchone()


def create_user_with_role(
    role: str,
    email: str,
    full_name: str,
    password: str,
    phone_number: str = "",
    institution: str = "",
    volunteer_id: str = "",
    requested_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    if role not in ("participant", "volunteer"):
        raise ValueError("Self-signup is only enabled for participant and volunteer.")
    if requested_user_id is not None and not (100000 <= requested_user_id <= 999999):
        raise ValueError("User ID must be a 6-digit number between 100000 and 999999.")

    normalized_email = email.strip().lower()
    pw_hash = hash_password(password)
    try:
        with db_cursor(commit=True) as cur:
            id_exists = requested_user_id is not None and _exists(
                cur, "SELECT 1 FROM `User` WHERE id = %s LIMIT 1", (requested_user_id,)
            )
            email_exists = _exists(cur, "SELECT 1 FROM `User` WHERE LOWER(email) = %s LIMIT 1", (normalized_email,))
            if id_exists and email_exists:
                raise ValueError(f"User ID {requested_user_id} and email {normalized_email} already exist.")
            if id_exists:
                raise ValueError(f"User ID {requested_user_id} already exists.")
            if email_exists:
                raise ValueError(f"An account with email {normalized_email} already exists.")

            if role == "participant" and _exists(
                cur, "SELECT 1 FROM `Participant` WHERE phone_number = %s LIMIT 1", (phone_number.strip(),)
            ):
                raise ValueError("A participant with this phone number already exists.")
            if role == "volunteer" and volunteer_id.strip() and _exists(
                cur, "SELECT 1 FROM `Volunteer` WHERE LOWER(volunteer_id) = %s LIMIT 1", (volunteer_id.strip().lower(),)
            ):
                raise ValueError("That volunteer ID is already taken.")

            user_id = requested_user_id if requested_user_id is not None else generate_unique_user_id(cur)
            cur.execute(
                "INSERT INTO `User` (id, email, full_name, password_hash, role) VALUES (%s, %s, %s, %s, %s)",
                (user_id, normalized_email, full_name.strip(), pw_hash, role.title()),
            )
            if role == "participant":
                cur.execute(
                    "INSERT INTO `Participant` (user_id, phone_number, institution) VALUES (%s, %s, %s)",
                    (user_id, phone_number.strip(), institution.strip()),
                )
            else:
                cur.execute(
                    "INSERT INTO `Volunteer` (user_id, volunteer_id) VALUES (%s, %s)",
                    (user_id, volunteer_id.strip() or None),
                )
    except pymysql.err.IntegrityError as exc:
        raise ValueError("User ID, email, phone number, or volunteer ID already exists.") from exc
    return {"id": user_id, "email": normalized_email, "full_name": full_name.strip()}


@auth_bp.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    role = str(data.get("role", "participant")).strip().lower()
    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    phone_number = str(data.get("phone_number", "")).strip()
    institution = str(data.get("institution", "")).strip()
    volunteer_id = str(data.get("volunteer_id", "") or data.get("volunteer_code", "")).strip()

    raw_user_id = data.get("requested_user_id")
    if raw_user_id is None:
        raw_user_id = data.get("user_id")
    raw_user_id_str = str(raw_user_id).strip() if raw_user_id is not None else ""
    requested_user_id = None
    if raw_user_id_str:
        if not raw_user_id_str.isdigit():
            return jsonify({"error": "User ID must be a 6-digit number between 100000 and 999999."}), 400
        requested_user_id = int(raw_user_id_str)

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email, and password are required"}), 400

    if role not in ("participant", "volunteer"):
        return jsonify({"error": "Self-signup is only enabled for participant and volunteer."}), 403

    if role == "participant" and (not phone_number or not institution):
        return jsonify({"error": "Phone number and institution are required"}), 400

    try:
        created = create_user_with_role(
            role=role,
            email=email,
            full_name=full_name,
            password=password,
            phone_number=phone_number,
            institution=institution,
            volunteer_id=volunteer_id,
            requested_user_id=requested_user_id,
        )
    except ValueError as exc:
        msg = str(exc)
        status = 409 if ("already exist" in msg.lower() or "already taken" in msg.lower()) else 400
        return jsonify({"error": msg}), status

    return jsonify({
        "message": "Registration successful",
        "user_id": created["id"],
        "email": created["email"],
        "full_name": created["full_name"],
        "role": role.title(),
    }), 201


@auth_bp.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    role = str(data.get("role", "")).strip().lower()
    identifier = str(data.get("identifier", "") or data.get("email", "")).strip()
    password = data.get("password", "")

    if not identifier or not password:
        return jsonify({"error": "Identifier (email, user ID, or role ID) and password are required"}), 400

    user = None
    matched_role = None

    if role:
        if role not in ROLE_TABLES:
            return jsonify({"error": "Invalid role selected"}), 400
        user = find_user_by_role_and_identifier(role, identifier)
        matched_role = role
    else:
        for candidate_role in ROLE_TABLES:
            found = find_user_by_role_and_identifier(candidate_role, identifier)
            if found:
                user = found
                matched_role = candidate_role
                break

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid role, identifier, or password"}), 401

    session.clear()
    session["user_id"] = user["id"]
    session["email"] = user["email"]
    session["full_name"] = user["full_name"]
    session["role"] = matched_role
    session["role_code"] = user.get("role_code")

    return jsonify({
        "message": "Login successful",
        "user_id": user["id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": matched_role.title(),
        "role_code": user.get("role_code"),
        "team_id": user.get("team_id"),
        "team_role": user.get("team_role"),
    }), 200


@auth_bp.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "Logged out"}), 200


@auth_bp.route("/api/me", methods=["GET"])
def me():
    if "user_id" not in session or session.get("role") not in ROLE_TABLES:
        return jsonify({"logged_in": False}), 200

    role = session["role"]
    with db_cursor() as cur:
        cur.execute(
            "SELECT u.id, u.email, u.full_name, u.role, p.team_id, p.team_role, "
            "COALESCE(a.admin_id, j.judge_id, v.volunteer_id) AS role_code "
            "FROM `User` u "
            "LEFT JOIN `Participant` p ON u.id = p.user_id "
            "LEFT JOIN `Volunteer` v ON u.id = v.user_id "
            "LEFT JOIN `Judge` j ON u.id = j.user_id "
            "LEFT JOIN `Admin` a ON u.id = a.user_id "
            "WHERE u.id = %s LIMIT 1",
            (session["user_id"],),
        )
        user = cur.fetchone()

    if not user:
        session.clear()
        return jsonify({"logged_in": False}), 200

    normalized_role = (user["role"] or role).strip().lower()
    return jsonify({
        "logged_in": True,
        "user_id": user["id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": normalized_role.title(),
        "role_code": user.get("role_code"),
        "team_id": user.get("team_id"),
        "team_role": user.get("team_role"),
    }), 200