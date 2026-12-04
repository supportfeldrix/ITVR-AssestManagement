"""Admin recovery tool for when nobody can log in. Run on the server, in the app folder:

  venv/bin/python manage.py reset-password <username>   set a new temporary password (must be changed at login)
  venv/bin/python manage.py unlock <username>           clear a login lockout
  venv/bin/python manage.py backup                      take a backup now
  venv/bin/python manage.py restore <file> [--yes]      replace ALL data with a backup file (name inside the
                                                        backups folder, or a full path). Stop the app first.
"""
import os
import sys

import app as A


def restore(args):
    assume_yes = "--yes" in args
    args = [a for a in args if a != "--yes"]
    if len(args) != 1:
        print(__doc__)
        return 2
    path = args[0]
    if not os.path.isfile(path) and os.path.isfile(os.path.join(A.BACKUP_DIR, path)):
        path = os.path.join(A.BACKUP_DIR, path)
    problem = A.validate_backup_file(path) if os.path.isfile(path) else "File not found: " + path
    if problem:
        print("Cannot restore: " + problem)
        return 1
    print("This replaces ALL data in %s with %s." % (A.DB_PATH, path))
    print("Make sure the app is stopped first. A safety copy of the current data is saved before replacing it.")
    if not assume_yes and input("Type RESTORE to continue: ").strip() != "RESTORE":
        print("Cancelled.")
        return 1
    result = A.restore_backup(path)
    print("Restored. Safety copy of the previous data: %s" % (result["safety"] or "none (there was no data)"))
    print("Start the app again. Everyone will need to sign in again.")
    return 0


def main(argv):
    if len(argv) < 2 or argv[1] not in ("reset-password", "unlock", "backup", "restore"):
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "restore":
        return restore(argv[2:])
    A.init_db()
    if cmd == "backup":
        info = A.run_backup()
        print("Backup written: %s/%s (%d bytes)" % (A.BACKUP_DIR, info["file"], info["size"]))
        return 0
    if len(argv) != 3:
        print(__doc__)
        return 2
    with A.DB_LOCK, A.get_db() as conn:
        user = conn.execute("SELECT id, username FROM users WHERE username=?", (argv[2],)).fetchone()
        if not user:
            print("No such user: %s" % argv[2])
            return 1
        conn.execute("DELETE FROM login_failures WHERE key=?", ("user:" + user["username"].lower(),))
        if cmd == "reset-password":
            pw = A.generate_temp_password()
            conn.execute("UPDATE users SET password_hash=?, must_change_password=1, active=1 WHERE id=?",
                         (A.generate_password_hash(pw, method="pbkdf2:sha256"), user["id"]))
            print("Temporary password for %s: %s" % (user["username"], pw))
            print("They must change it at next login.")
        else:
            print("Unlocked %s" % user["username"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
