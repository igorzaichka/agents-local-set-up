"""Import first in every test that runs git: `import git_env  # noqa: F401`.

`git commit` exports GIT_DIR / GIT_INDEX_FILE to its hooks, and pre-commit runs this suite as a hook. Those variables
override the working directory, so a test's `git init` or `git add` in a temp dir would change the real repository.
"""

import os

REPO_VARS = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_DIR",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_WORK_TREE",
)
for _var in REPO_VARS:
    os.environ.pop(_var, None)
