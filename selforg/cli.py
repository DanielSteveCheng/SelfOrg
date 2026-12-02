"""`selforg` on the command line: a few maintenance commands. The app itself is the desktop app
(desktop/), which starts the engine with `python -m selforg.api`."""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from selforg.config import config_path, load_config
from selforg.core import skills


def main() -> None:
    parser = argparse.ArgumentParser(prog="selforg", description=__doc__)
    parser.add_argument("--vault", type=Path, help="use this vault folder instead of the one in config.toml")
    parser.add_argument("--config", action="store_true", help="open this computer's settings file (config.toml)")
    parser.add_argument("--install-skills", action="store_true",
                        help="copy SelfOrg's skills into Claude Code (~/.claude/skills)")
    parser.add_argument("--sample-data", action="store_true",
                        help="add sample notes, study material and Learn topics to your vault")
    parser.add_argument("--remove-sample-data", action="store_true",
                        help="delete exactly the files --sample-data added")
    args = parser.parse_args()
    config = load_config()
    root = args.vault or config.vault

    if args.config:
        print(f"Settings file: {config_path()}")
        if os.name == "nt":
            os.startfile(config_path())  # opens in the default .toml editor
        else:
            subprocess.run([os.environ.get("EDITOR", "nano"), str(config_path())], check=False)
    elif args.sample_data or args.remove_sample_data:
        from selforg.core import sample_data
        root.mkdir(parents=True, exist_ok=True)
        if args.sample_data:
            created = sample_data.create(root)
            print(f"Added {len(created)} sample files to {root} (existing files were left alone).")
            print("Remove them any time with: selforg --remove-sample-data")
        else:
            removed = sample_data.remove(root)
            print(f"Removed {len(removed)} sample files from {root}.")
    elif args.install_skills:
        for path in skills.install():
            print(f"Installed skill: {path}")
        print('Claude Code can now use them anywhere, e.g. ask: "make flashcards from my CS201 notes".')
    else:
        parser.print_help()
        print("\nTo use SelfOrg, start the desktop app (in desktop/: npm run dev, or the installed SelfOrg).")


if __name__ == "__main__":
    main()
