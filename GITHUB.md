# Sharing Thingy on GitHub

Existing repository:
https://github.com/PepaAp/Thingy-Firmware/tree/rust-version-progress

## Share with a friend

1. The repository is public by the owner's choice, so friends can clone the
   Rust branch or use Code → Download ZIP without a GitHub account. Invite
   collaborators only if they should have write access.
2. Publish the release archive, Thingy-Installer-v0.11.0.zip, as a GitHub Release
   asset. Check that the selected target branch is `rust-version-progress`.
   Inspect the branch first and ensure its source matches the release version.
3. Suggested release tag: `v0.11.0` (if it does not exist already).
   Suggested title: `Thingy v0.11.0 — Fresh installation`.
4. Copy the download instructions from README.md into the release notes.
   Mark it as a prerelease until an independent fresh-Pi installation is tested.
5. Your friend downloads the ZIP from Releases and follows README.md. For a
   private repository they should download while signed in; never put a
   GitHub access token into the Pi installer.

## Source and release maintenance

The Rust branch uses the same source layout as the installer archive.
The archive has one clean project directory, `thingy/`, plus a root installer
and documentation. Its Rust version is 0.11.0. Before committing anything,
inspect the existing branch layout (it may already be rooted at Cargo.toml).
Do not replace an existing repository wholesale or overwrite its history.
Use a normal feature branch and pull request. In a source-root repository,
the new distribution helpers belong alongside the source as follows:

- `thingy/deploy/Thingy-Autostart.sh` → `deploy/Thingy-Autostart.sh`
- `thingy/deploy/finish-setup.sh` → `deploy/finish-setup.sh`
- `thingy/deploy/boot-splash/` → `deploy/boot-splash/`
- `thingy/.gitignore` → merge the privacy exclusions into the existing file
- `install.sh` and this document can live in a distribution folder together
  with the packaged source layout, or the installer can be adapted to a
  checked-out source root once the repository layout is verified.

Don't accidentally commit `target/`, `benchmarks/`, `.thingy-backups/`,
private config, downloaded/generated credentials or Windows binaries.

## Release upload using GitHub CLI (optional)

Authenticate on your own computer with `gh auth login`, confirm the branch's
source and tag, and place the ZIP in the current folder. If v0.11.0 is a new
tag (verify first), the following creates a draft for review:

```bash
gh release create v0.11.0 Thingy-Installer-v0.11.0.zip \
  --repo PepaAp/Thingy-Firmware \
  --target rust-version-progress \
  --title "Thingy v0.11.0 — Fresh installation" \
  --notes "Fresh-install package for Pi Zero 2 W + MPI4305; see README.md inside the ZIP." \
  --prerelease --draft
```

If a release/tag already exists, inspect it instead of creating another or
overwriting its assets. Only publish the draft after reviewing it. A release
asset is different from committing the source files: keep the branch itself
current via reviewed source changes. The ZIP can also be transferred directly
without GitHub.
