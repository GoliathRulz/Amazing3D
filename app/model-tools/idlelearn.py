# app/model-tools/idlelearn.py - One round of practice: takes lessons from the library's finished models with the rules
# pack's learn.py, passing over the models whose lessons the person took back.
# Flow: main() lists the finished models, leaves out those named in undone.jsonl, and hands the rest to learn.py.
# Works with: learn.rs (runs it with the model tools' Python), kit/tools/learn.py and bodystart.py (do the work).
# Usage: idlelearn.py <kit folder> <learning folder> <models folder> <minutes>    (0 minutes only counts what is known)
# learn.py's last line is what learn.rs reads. Exit 0, 3 when the rules pack cannot practise yet, 1 anything else.
import json
import os
import sys


def taken_back(path):
    """Reads the tags of the lessons the person took back, so they are not learned again."""
    tags = set()
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                try:
                    tags.add(json.loads(line)['tag'])
                except (ValueError, KeyError, TypeError):
                    continue
    return tags


def main():
    """Runs one round of practice, or only counts what is known."""
    kit, home, models, minutes = sys.argv[1:5]
    tools = os.path.join(kit, 'tools')
    if not os.path.isfile(os.path.join(tools, 'learn.py')):
        print('Learning needs a newer rules pack: press Updates, then Check now.')
        sys.exit(3)
    sys.path.insert(0, tools)
    import bodystart
    import learn

    back = taken_back(os.path.join(home, 'undone.jsonl')) | taken_back(os.path.join(home, 'unread.jsonl'))
    take = learn.lesson

    def lesson(path, others, cache):
        """Takes one lesson, and notes a model that cannot be read, so it does not hold up the others for ever."""
        try:
            return take(path, others, cache)
        except (Exception, SystemExit):
            with open(os.path.join(home, 'unread.jsonl'), 'a', encoding='utf-8') as f:
                f.write(json.dumps({'tag': learn.tag(path)}) + '\n')
            raise

    learn.lesson = lesson
    paths = [p for p in bodystart.models([models]) if learn.tag(p) not in back]
    sys.argv = ['learn.py', os.path.join(home, 'store'), '--minutes', minutes, '--models', *paths]
    if float(minutes) == 0:
        sys.argv.append('--status')
    learn.main()


if __name__ == '__main__':
    main()
