# GitHub and SSH keys on Batocera

This guide covers [Batocera Media Desk](https://github.com/lamcnguyen89/Batocera_Media_Desk) on a Raspberry Pi 5 running Batocera 43.1. This device uses **Dropbear SSH**. Use `dropbearkey` to generate a key and `ssh -i` to select it.

**On the current device**, the key and GitHub connection already work. Start with [Everyday use](#everyday-use). You can skip key generation.

**On a new device**, start with [First-time setup](#first-time-setup).

Run commands in a Batocera SSH session unless instructed otherwise. From your computer, open a terminal and run `ssh root@batocera.local`. If that name does not resolve, replace it with the IP address shown in Batocera’s network settings.

| Location | Purpose |
| --- | --- |
| `/userdata/system/media-desk-repo` | Git working copy. Edit and commit files here. |
| `/userdata/system/media-desk` | Running application and local data |
| `/userdata/system/media-desk-tools` | Git program and shell settings |
| `/userdata/system/.ssh/media_desk` | Private key. Keep it on the device. |
| `/userdata/system/.ssh/media_desk.pub` | Public key. This goes to GitHub. |

## Everyday use

### Check your connection

~~~bash
cd /userdata/system/media-desk-repo
git --version
git status -sb
git remote -v
git ls-remote --symref origin HEAD
~~~

The remote named `origin` should point to `git@github.com:lamcnguyen89/Batocera_Media_Desk.git`. A commit ID from the last command confirms Git can read the repository.

### Set your commit identity once

Git records a name and email on each commit. The SSH key handles authentication separately. Replace **both** example values. For privacy, copy your exact GitHub-provided `noreply` address from [GitHub email settings](https://github.com/settings/emails).

~~~bash
cd /userdata/system/media-desk-repo
git config --local user.name "Your Name"
git config --local user.email "YOUR_GITHUB_NOREPLY_ADDRESS"
git config --local --get user.name
git config --local --get user.email
~~~

These settings apply only to this working copy. See [GitHub’s commit email guide](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address).

### Save your changes to GitHub

Before editing, check `git status`. If your working tree is clean, run `git pull --ff-only` to download updates. Edit files in the working copy.

For example, to include this guide in your next commit, run the following commands. For other changes, substitute the paths of the files you edited.

~~~bash
cd /userdata/system/media-desk-repo
git status --short
git add -- documents/GitHub-Setup-on-Batocera.md
git diff --cached
~~~

The diff shows what you staged for the next commit. Press **q** if a viewer opens. Review it for secrets or unexpected changes before continuing.

~~~bash
git commit -m "Document GitHub setup on Batocera"
git push --dry-run origin main
git push origin main
git status -sb
~~~

A **commit** saves a local snapshot. A **push** sends local commits to GitHub. A dry run previews the push without uploading the commit. A real push requires write permission and can be subject to branch rules.

**Deployment is separate.** Pushing to GitHub and pulling into the working copy leave the running Media Desk installation unchanged. Keep passwords, certificates, SSH keys, databases, personal media and caches out of Git.

## First-time setup

### 1. Check the tools

~~~bash
echo "$HOME"
command -v ssh dropbearkey git
uname -m
~~~

On this device, the home folder is `/userdata/system` and the architecture is `aarch64`. If Git is missing, see [Git command not found](#git-command-not-found). You can set up SSH before Git is available.

### 2. Select the GitHub repository

On your computer, open the existing repository. For a separate project, create a repository on GitHub and copy its **Code → SSH** address. Substitute that address in the commands below. Cloning preserves any README and commits already on GitHub.

### 3. Generate a dedicated key on Batocera

Your computer uses SSH to connect to Batocera. Batocera uses a separate connection to GitHub. The following key belongs to the second connection.

~~~bash
mkdir -p /userdata/system/.ssh
chmod 700 /userdata/system/.ssh
ls -la /userdata/system/.ssh
~~~

**If the file named `media_desk` already exists, skip the next block.** Replacing it would break the existing connection. On a fresh device, generate the key once.

~~~bash
dropbearkey -t ed25519 -f /userdata/system/.ssh/media_desk
chmod 600 /userdata/system/.ssh/media_desk
~~~

Print the public key. This works even if the separate `.pub` file is missing.

~~~bash
dropbearkey -y -f /userdata/system/.ssh/media_desk
~~~

Copy only the entire line starting with `ssh-ed25519`. Omit the heading and fingerprint. Optionally, save a public copy for later.

~~~bash
dropbearkey -y -f /userdata/system/.ssh/media_desk | grep '^ssh-ed25519 ' > /userdata/system/.ssh/media_desk.pub
~~~

Never display or upload the contents of the private file `media_desk`. Batocera can expose `/userdata` through its network share. Restrict access to that share. A share running as root can bypass ordinary file permissions.

### 4. Register the public key with GitHub

1. Open the repository’s [Settings → Deploy keys](https://github.com/lamcnguyen89/Batocera_Media_Desk/settings/keys) and select **Add deploy key**.
2. Enter a recognizable title such as **Batocera Raspberry Pi 5**.
3. Paste the `ssh-ed25519` line into **Key**.
4. **Check Allow write access if you want to push commits from Batocera.** Leave it unchecked for a device that only downloads updates.
5. Select **Add key**.

A deploy key belongs to one repository. If the device is lost or the private key is exposed, remove that deploy key from GitHub immediately and generate a replacement. See [GitHub’s deploy key guide](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys).

### 5. Test authentication

~~~bash
ssh -i /userdata/system/.ssh/media_desk -T git@github.com
~~~

On first connection, compare the displayed host fingerprint with [GitHub’s published SSH fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints) for the same algorithm. Accept only if they match. This verifies GitHub’s server. The fingerprint from `dropbearkey` identifies your own device key.

A successful response names the repository, confirms authentication and explains that GitHub does not offer shell access. That message is expected, even if SSH exits with status 1. See [Testing your SSH connection](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/testing-your-ssh-connection).

### 6. Link the folder to GitHub

**For a fresh clone**, run this only if the destination folder does not already exist.

~~~bash
cd /userdata/system
git clone -c core.sshCommand='ssh -i /userdata/system/.ssh/media_desk' \
  -c ssh.variant=dropbear -c protocol.version=0 \
  git@github.com:lamcnguyen89/Batocera_Media_Desk.git media-desk-repo
~~~

**For an existing Git checkout**, use the following commands if you need to restore its connection settings. If `git status` says this is not a Git repository, stop and check the folder.

~~~bash
cd /userdata/system/media-desk-repo
git status
git config --local core.sshCommand 'ssh -i /userdata/system/.ssh/media_desk'
git config --local ssh.variant dropbear
git config --local protocol.version 0
git remote -v
~~~

Only if `origin` is missing, add it with this command.

~~~bash
git remote add origin git@github.com:lamcnguyen89/Batocera_Media_Desk.git
~~~

These settings select the private key, tell Git to use Dropbear-compatible options and avoid a protocol negotiation warning on this device. They stay in the local Git configuration. Return to [Everyday use](#everyday-use) to verify the connection and set your commit identity.

## Troubleshooting

### Git command not found

This device has a separate Git installation. Reload it in your current SSH session.

~~~bash
source /userdata/system/media-desk-tools/git-env.sh
git --version
~~~

The current device loads this file from both `~/.profile` and `~/.bashrc`. Reconnecting also works. The script sets the helper paths needed if Git reports that it cannot run `maintenance` or `commit-graph`.

**On another matching ARM64 Batocera system**, the Git tools are separate from the Media Desk repository. To transfer them, first run this on the original device.

~~~bash
tar -czf /userdata/system/media-desk-tools.tar.gz -C /userdata/system media-desk-tools
~~~

Using your computer, copy that archive to the new device’s `/userdata/system/` folder. On the new device, only if the tools folder is absent, run the following.

~~~bash
cd /userdata/system
tar -xzf media-desk-tools.tar.gz
source /userdata/system/media-desk-tools/git-env.sh
git --version
~~~

For persistence, add the following line once to both `/userdata/system/.profile` and `/userdata/system/.bashrc`, preserving existing content.

~~~bash
[ -r /userdata/system/media-desk-tools/git-env.sh ] && . /userdata/system/media-desk-tools/git-env.sh
~~~

Use a compatible Git package for other architectures. Generate a separate SSH key on each device.

### Other common messages

| Message | What to check |
| --- | --- |
| `ssh-keygen: command not found` | Use `dropbearkey` as shown in step 3. |
| `Permission denied (publickey)` | Repeat step 5. Check the private key path and compare its public key with the repository’s deploy key. |
| `Repository not found` | Check the owner and repository in `git remote -v` and confirm the deploy key belongs to that repository. |
| Push denied, but pull works | Check deploy key write access and branch rules. A read-only key can authenticate successfully. |
| `Author identity unknown` | Set the local commit name and email under Everyday use. |
| `Everything up-to-date` | Run `git status`. Only committed changes are pushed. Verify you edited the working copy. |
| Push rejected as non-fast-forward | Run `git fetch origin` and inspect `git log --oneline --graph --all -12`. Reconcile histories before pushing. Avoid force-pushing. |
| Host key changed | Stop and verify GitHub’s published fingerprint before accepting a replacement. |
