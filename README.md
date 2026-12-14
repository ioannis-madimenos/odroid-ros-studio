# ODROID ROS Studio

A local web IDE for programming ROS 2 on an ODROID (or any Linux board) from your laptop.
Your browser talks to a small server on **127.0.0.1**; that server holds the SSH connection.

## Start

    ./run.sh            # first run installs aiohttp + asyncssh into ./.venv
    python3 server.py   # same thing; works from PyCharm too (it creates ./.venv itself if needed)
    ./run.sh --port 9000 --no-browser

It prints a URL containing a one-time access token and opens it in your browser.
Open that URL (not just `127.0.0.1:8765`), otherwise you get "401".

Needs: Python 3.9+ with the `venv` module (CachyOS/Arch: included with `python`). No internet needed after
the first install: the editor (Monaco) and terminal (xterm.js) are bundled in `static/vendor`.

## Use

1. **Connect…**: host/IP of the board, your normal user, password (or leave empty to use your SSH key/agent).
   The first time, verify the fingerprint and click *Trust & connect*. After re-flashing the board the
   key changes; the dialog offers *Forget old key*.
2. **Files** (left): the workspace folder (Settings, default `~/ros2_ws`). Click to open, right-click for
   rename/delete/new. **Ctrl+S** saves to the board. If the file changed on the board meanwhile you are asked
   before overwriting.
3. **Build / Test / Run… / Launch… / New package… / Command…** (top right) run on the board with ROS sourced
   (`/opt/ros/<distro>/setup.bash`, then `<workspace>/install/setup.bash`). Output appears in the **Jobs** tab,
   where you can also type into a running job (e.g. a teleop node) and stop it (sends Ctrl-C).
4. **Terminal**: a normal login shell on the board.
5. **ROS** tab: live lists of nodes, topics and services. Select a topic and click *Echo* or *Rate (hz)*.

Build uses `colcon build --symlink-install --parallel-workers 2` (change in Settings; keep it low on the N2).

## Security

* Listens on 127.0.0.1 only. Needs the token cookie. Rejects other `Host`/`Origin` headers, so a web page
  you visit cannot drive your board through this server.
* SSH host keys are checked against `~/.ssh/known_hosts`; unknown hosts need your confirmation.
* Passwords are kept in memory only. Anything you can do in the app can run commands on the board (that is its
  purpose), so don't expose the port to other machines.

## Notes

* ROS commands run via `bash -lc` with the setup files sourced explicitly. Aliases in `~/.bashrc` are not used there
  (the Terminal tab does load `~/.bashrc`).
* Files above 2 MB or non-UTF-8 files are not opened in the editor.
* The terminal and jobs stop when you disconnect or close the server.

Bundled libraries (MIT): Monaco Editor (Microsoft), xterm.js.
