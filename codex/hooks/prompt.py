"""General terse-output reminder; no project workflow is installed globally."""

import json
import sys


def main():
    event = json.load(sys.stdin)
    output = {}
    if event.get("hook_event_name") == "UserPromptSubmit":
        output = {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": "TERSE: answer first; <=5 lines unless detail requested or necessary for clarity. "
                "No filler. Preserve exact errors, code and verification evidence.",
            }
        }
    print(json.dumps(output))


if __name__ == "__main__":
    main()
