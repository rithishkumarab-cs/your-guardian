# Owner: put the accepted prototype on GitHub

This setup is for the working folder, not a fresh copy of the app. Extract
the team setup patch in the existing project folder beside app.py. It changes
documentation and adds a checker; it does not change analysis or interface code.

## 1. Verify the existing folder in VS Code

In PowerShell, after stopping the server:

```powershell
cd "D:\A B Rithishkumar\YourGuardian"
python verify_project.py
python -m unittest discover -s tests -v
git --version
git status
```

If `git status` says the folder is not a Git repository, proceed below.
If it already has a repository or remote, inspect `git remote -v` first;
do not overwrite an existing remote or force-push.

## 2. Create an EMPTY private repository

Open https://github.com/new in your signed-in browser.
- Owner: rithishkumarab-cs
- Repository name: your-guardian
- Visibility: **Private**, recommended until team agrees on publication rights.
- Description: Local predictive road safety intelligence prototype.
- Do not initialize with a README, gitignore or license.

Create repository. If a different name is selected, replace the origin URL
below with GitHub's displayed clone URL, and adjust the README clone command.

## 3. Stage and review only accepted files

For a new local repo:

```powershell
git init -b main
python verify_project.py --stage
git status --short
git diff --cached --stat
```

Check that the list includes source, models, artwork, voices, tests, and
documentation; **no virtual environment or raw clips**. The checker refuses
to stage if unexpected files are already tracked. It never deletes files.
If a file is missing, stop and check the actual laptop folder; do not push
an incomplete snapshot. If Git asks for an author identity, configure the
user's own name/email (or their GitHub no-reply email) before committing.

## 4. Commit and push

Only after reviewing the staged list:

```powershell
git commit -m "Initial Your Guardian Round 1 prototype"
git remote add origin https://github.com/rithishkumarab-cs/your-guardian.git
git remote -v
git push -u origin main
```

Authenticate via the Git Credential Manager / GitHub browser prompt if
asked. Never paste a password or access token into repository files.
This is a first snapshot, not fabricated historical commits.

## 5. Invite the team

Open the new repository on GitHub. Go to **Settings > Collaborators
(or Collaborators and teams) > Add people**. Enter each teammate's exact
GitHub username, send the invitation and have them accept it. A private
repo URL alone does not provide access.

Share the README link. Ask each teammate to clone, set up the environment,
download optional samples and launch CPU mode first. They can choose
DirectML if supported. Do not upload a new ZIP for every change; create
feature branches and PRs as described in CONTRIBUTING.md.

## File decisions

The two official weights are smaller than GitHub's single-file warning
threshold (50 MiB); ordinary Git CLI push is suitable and retains their
upstream license. Do not use the browser file-upload route for the large
weights. The input clips are linked with exact names and checksums, and
the sample downloader places them locally. No raw third-party video files
are staged by default, even for the private team repository. If you later
obtain rights to redistribute a specific clip, choose a deliberately
reviewed sharing method and do not include personal surveillance footage.

GitHub documentation:
- https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github
- https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
- https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository
