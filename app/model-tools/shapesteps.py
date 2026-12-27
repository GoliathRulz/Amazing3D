# app/model-tools/shapesteps.py - what the shape and person jobs share: progress, stopping and running a program.
# Flow: a job tells the page where it is with say(), and runs each long program with run(), which ends that program and
# everything it started when the person presses Stop or the time is up.
# Works with: shapesetup.py, autoshape.py, personsetup.py and autoperson.py (use it), shape.rs and person.rs (read
# progress.txt and write the stop file).
import os
import signal
import subprocess
import sys
import tempfile
import time

# The file the page reads to show where a job is, and the file whose presence asks the job to stop.
PROGRESS = 'progress.txt'
STOP = 'stop'
# Seconds between two looks at the stop file while a program runs.
LOOK = 1.0
# How much of a running program's latest output, in bytes, a job reads to tell where it is.
TAIL = 1 << 14
# What Windows says, in English or by number, when a security policy blocks a program file.
BLOCKED = ('Application Control policy', 'WinError 4551', 'WinError 1260')


def leave(said):
    """Says in plain words why the job cannot be done here, and ends with the code for it."""
    print(said)
    sys.exit(3)


def say(folder, words):
    """Tells the page where the job is."""
    with open(os.path.join(folder, PROGRESS), 'w', encoding='utf-8') as f:
        f.write(words)


def stop_asked(folder):
    """Ends the job when the person asked it to stop."""
    if os.path.exists(os.path.join(folder, STOP)):
        leave('Stopped, as you asked.')


def end_all(child):
    """Ends a program and everything it started: a shape run's own workers hold the graphics card otherwise."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(child.pid)], capture_output=True)
    else:
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def run(folder, args, seconds, env=None, each=None):
    """Runs a program and returns its exit code and output, ending it on Stop or after so many seconds. each, when
    given, is called once a look with what the program has printed so far, so a long job can tell where it is."""
    # its output goes to a file, so a program that prints a lot never waits for a reader
    with tempfile.TemporaryFile() as out:
        child = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env, start_new_session=os.name != 'nt'
        )
        end = time.monotonic() + seconds
        while child.poll() is None:
            if os.path.exists(os.path.join(folder, STOP)):
                end_all(child)
                leave('Stopped, as you asked.')
            if time.monotonic() > end:
                end_all(child)
                leave('It was stopped after %d minutes: this took too long on this machine.' % (seconds // 60))
            if each:
                out.seek(max(0, os.fstat(out.fileno()).st_size - TAIL))
                each(out.read().decode('utf-8', 'replace'))
            time.sleep(LOOK)
        out.seek(0)
        said = out.read().decode('utf-8', 'replace')
    if any(x in said for x in BLOCKED):
        leave(
            'Windows blocked one of the shape tools (Smart App Control or a policy on this PC). '
            'Leave that protection on: shapes cannot be made on this PC.'
        )
    return child.returncode, said
