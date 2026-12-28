"""Version and publish E-Link without committing generated versions back to main."""
from __future__ import annotations
import argparse
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
TAG_RE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA_RE = re.compile(r"[0-9a-f]{40}")
ROOT = Path(__file__).resolve().parent.parent
REPO = "XxD4rkNoahtorious666xX/ELink-library"
PROJECT_SECTION = re.compile(r"(?ms)^\[project\][ \t]*\r?\n(.*?)(?=^\[|\Z)")
PROJECT_VERSION = re.compile(r'(?m)^(version[ \t]*=[ \t]*)(["\'])([^"\'\r\n]+)\2([ \t]*(?:#.*)?\r?)$')

def run(*args, cwd=ROOT):
    p=subprocess.run(args,cwd=cwd,check=True,text=True,encoding="utf-8",
                     stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    return p.stdout.strip()

def git(*args):return run("git",*args)
def gh(*args):return run("gh",*args)

def ver(value):
    m=VERSION_RE.fullmatch(value)
    if not m:raise ValueError(f"Expected stable X.Y.Z version, got {value!r}.")
    return tuple(map(int,m.groups()))

def fmt(value):return ".".join(map(str,value))

def read_project(root):
    p=root/"pyproject.toml"
    s=p.read_text(encoding="utf-8")
    section=PROJECT_SECTION.search(s)
    if not section:raise ValueError("Missing [project] in pyproject.toml.")
    matches=list(PROJECT_VERSION.finditer(section.group(1)))
    if len(matches)!=1:raise ValueError("Expected exactly one static [project].version.")
    ver(matches[0].group(3))
    return p,s,section,matches[0]

def base_version(root=ROOT):
    return read_project(root)[3].group(3)

def choose_version(base, known, bump):
    base=ver(base)
    if not known:return fmt(base)
    top=max(ver(v) for v in known)
    a,b,c=top
    if bump=="major":new=(a+1,0,0)
    elif bump=="minor":new=(a,b+1,0)
    elif bump=="patch":new=(a,b,c+1)
    else:raise ValueError("Invalid bump.")
    return fmt(max(base,new))

def auto_bump(message):
    first=message.splitlines()[0].strip().lower() if message.splitlines() else ""
    if first.startswith("major:"):return "major"
    if first.startswith("minor:"):return "minor"
    return "patch"

def replace_one(text,pattern,replacement,label):
    updated,n=re.subn(pattern,replacement,text,flags=re.M)
    if n!=1:raise ValueError(f"Expected one version field in {label}, found {n}.")
    return updated

def planned_version_files(root, version):
    """Validate every present package metadata file before writing any."""
    ver(version)
    p,s,section,m=read_project(root)
    old=section.group(1)
    new=old[:m.start(3)]+version+old[m.end(3):]
    changes={p:s[:section.start(1)]+new+s[section.end(1):]}
    p=root/"CMakeLists.txt"
    if p.exists():
        s=p.read_text(encoding="utf-8")
        changes[p]=replace_one(s,r"(?i)(\bproject\s*\(\s*ElektraELink\s+VERSION\s+)\d+\.\d+\.\d+",
                               lambda m:m[1]+version,p.name)
    p=root/"library.json"
    if p.exists():
        s=p.read_text(encoding="utf-8")
        d=json.loads(s)
        if not isinstance(d,dict) or not isinstance(d.get("version"),str):
            raise ValueError("library.json missing top-level version.")
        ver(d["version"])
        # Preserve original formatting except the version. Restrict to unique version field.
        changes[p]=replace_one(s,r'("version"\s*:\s*")\d+\.\d+\.\d+(")',
                               lambda m:m[1]+version+m[2],p.name)
        if json.loads(changes[p])["version"]!=version:raise ValueError("library.json version not updated.")
    p=root/"library.properties"
    if p.exists():
        s=p.read_text(encoding="utf-8")
        changes[p]=replace_one(s,r"^(version\s*=\s*)\d+\.\d+\.\d+[ \t]*$",
                               lambda m:m[1]+version,p.name)
    return changes

def apply_version(root,version):
    changes=planned_version_files(root,version)
    for p,s in changes.items():
        p.write_text(s,encoding="utf-8")
    return [p.name for p in changes]

def validate_context():
    repo=os.environ["GITHUB_REPOSITORY"]
    if repo.casefold()!=REPO.casefold():raise RuntimeError("Wrong repository for E-Link publication.")
    sha=os.environ["GITHUB_SHA"]
    if not SHA_RE.fullmatch(sha):raise RuntimeError("Invalid GITHUB_SHA.")
    if os.environ.get("GITHUB_REF")!="refs/heads/main":raise RuntimeError("Only main can publish.")
    if git("rev-parse","HEAD")!=sha:raise RuntimeError("Checkout doesn't match event commit.")
    return repo,sha

def releases(repo):
    pages=json.loads(gh("api","--paginate","--slurp",f"repos/{repo}/releases?per_page=100"))
    return {r["tag_name"]:r for page in pages for r in page}

def tags():
    return [t for t in git("tag","--list","v*").splitlines() if TAG_RE.fullmatch(t)]

def matches_source(tag,sha):
    target=git("rev-parse",f"{tag}^{{commit}}")
    if target==sha:
        # Existing manual tag pointed directly to source.
        return True
    text=git("for-each-ref","--format=%(contents:subject)",f"refs/tags/{tag}")
    if text!=f"ELink-Source: {sha}":return False
    return git("show","-s","--format=%P",target)==sha

def emit(version,skip):
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:
        f.write(f"version={version}\nskip={'true' if skip else 'false'}\n")
    print(f"Version: {version}; skip: {skip}")

def remote_main():
    line=git("ls-remote","origin","refs/heads/main")
    return line.split()[0] if line else ""

def prepare(bump):
    base=base_version()
    # Pull requests and non-main manual runs only test the checked-in version.
    if os.environ.get("GITHUB_REF")!="refs/heads/main":
        emit(base,False);return
    repo,sha=validate_context()
    if remote_main()!=sha:
        print("A newer main commit exists; skipping obsolete publication.")
        emit(base,True);return
    rel=releases(repo)
    known=tags()
    matching=sorted([t for t in known if matches_source(t,sha)],key=lambda t:ver(t[1:]),reverse=True)
    for tag in matching:
        r=rel.get(tag)
        if r and not r.get("draft"):
            print(f"This source is already published as {tag}.")
            emit(tag[1:],True);return
    if matching:
        candidate=matching[0]
        newest=max([ver(t[1:]) for t in known]+[ver(t[1:]) for t in rel if TAG_RE.fullmatch(t)])
        if ver(candidate[1:])==newest:
            print(f"Resuming unpublished tag {candidate}.")
            emit(candidate[1:],False);return
    if bump=="auto":bump=auto_bump(git("show","-s","--format=%B",sha))
    taken=set(known)|{t for t in rel if TAG_RE.fullmatch(t)}
    version=choose_version(base,[t[1:] for t in taken],bump)
    emit(version,False)

def sha256(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def wheel_version(path):
    with ZipFile(path) as z:
        entries=[n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
        if len(entries)!=1:raise ValueError(f"Invalid wheel metadata: {path.name}")
        return BytesParser().parsebytes(z.read(entries[0]))["Version"]

def collect_wheels(root,version,out,expected=9):
    """Require one wheel from each existing CI matrix job."""
    # Artifact names are fixed by the previous workflow.
    variants={f"elink-{osname}-py{py}" for osname in ("Windows","Linux")
              for py in ("3.9","3.10","3.11","3.12","3.13") if not (osname=="Linux" and py=="3.9")}
    dirs={p.name:p for p in root.iterdir() if p.is_dir()}
    if set(dirs)!=variants or len(dirs)!=expected:
        raise ValueError(f"Missing/unexpected wheel artifacts: {sorted(variants-set(dirs))}; actual={sorted(dirs)}")
    out.mkdir(parents=True,exist_ok=False)
    import shutil
    files={}
    for name,d in sorted(dirs.items()):
        wheels=list(d.rglob("*.whl"))
        if len(wheels)!=1:raise ValueError(f"{name}: expected one wheel.")
        wheel=wheels[0]
        if wheel_version(wheel)!=version:
            raise ValueError(f"{wheel.name}: wheel metadata does not match version {version}.")
        if wheel.name in files:
            if sha256(files[wheel.name])!=sha256(wheel):
                raise ValueError(f"Conflicting wheels: {wheel.name}")
        else:
            dest=out/wheel.name
            shutil.copy2(wheel,dest)
            files[wheel.name]=dest
    return files

def ensure_release_tag(version,sha):
    tag=f"v{version}"
    # All build jobs used the same source commit plus apply_version().
    changed=apply_version(ROOT,version)
    git("add","--",*changed)
    tree=git("write-tree")
    if tag in tags():
        if not matches_source(tag,sha):raise RuntimeError("Existing tag belongs to different source; refusing overwrite.")
        if git("rev-parse",f"{tag}^{{tree}}")!=tree:
            raise RuntimeError("Existing tag has different versioned source tree; refusing overwrite.")
        return tag
    git("config","user.name","github-actions[bot]")
    git("config","user.email","41898282+github-actions[bot]@users.noreply.github.com")
    # Tag the generated snapshot, never push this extra commit to main.
    git("commit","--allow-empty","-m",f"Release E-Link {tag}")
    git("tag","-a",tag,"-m",f"ELink-Source: {sha}")
    git("push","origin",f"refs/tags/{tag}")
    return tag

def verify_assets(release,files):
    actual={a["name"]:a for a in release.get("assets",[])}
    if len(actual)!=len(files) or set(actual)!=set(files):
        raise ValueError("Release is missing an asset or contains unexpected assets.")
    for name,p in files.items():
        a=actual[name]
        if a["size"]!=p.stat().st_size or a["state"]!="uploaded":
            raise ValueError(f"Release asset size or state mismatch: {name}")
        digest=a.get("digest")
        if digest and digest.lower()!="sha256:"+sha256(p):
            raise ValueError(f"Release asset SHA-256 mismatch: {name}")

def publish(version,artifact_dir):
    ver(version)
    repo,sha=validate_context()
    if remote_main()!=sha:
        print("Main advanced while building; newer workflow will publish.")
        return
    tag=f"v{version}"
    existing=releases(repo).get(tag)
    if existing and not existing.get("draft"):
        if tag in tags() and matches_source(tag,sha):
            print("Already published; no changes.")
            return
        raise RuntimeError("Release already exists with different source.")
    output=ROOT/"release-wheels"
    files=collect_wheels(Path(artifact_dir),version,output)
    tag=ensure_release_tag(version,sha)
    # Source ZIP built from exactly the tagged, versioned source tree.
    archive=output/f"Elektra-ELink-{version}-source.zip"
    git("archive","--format=zip",f"--prefix=Elektra-ELink-{version}/",f"--output={archive}",tag)
    files[archive.name]=archive
    sums=output/"SHA256SUMS.txt"
    sums.write_text("".join(f"{sha256(path)}  {name}\n" for name,path in sorted(files.items())),encoding="utf-8")
    files[sums.name]=sums
    marker=f"ELink-Source: {sha}"
    if existing:
        if marker not in (existing.get("body") or "").splitlines():
            raise RuntimeError("Existing draft is not an automated release of this source; refusing overwrite.")
        if set(a["name"] for a in existing.get("assets",[]))-set(files):
            raise RuntimeError("Existing draft contains unexpected assets; refusing overwrite.")
    else:
        gh("release","create",tag,"--repo",repo,"--verify-tag","--draft",
           "--title",f"Elektra E-Link {version}","--notes",f"{marker}\n\nCompiled Python wheels and versioned C++/Python source.",
           "--generate-notes")
    # Only an owned draft can be retried, never clobber a published release.
    draft=releases(repo).get(tag)
    if not draft or not draft.get("draft") or marker not in (draft.get("body") or "").splitlines():
        raise RuntimeError("Cannot confirm owned draft release.")
    if set(a["name"] for a in draft.get("assets",[]))-set(files):
        raise RuntimeError("Draft contains unexpected assets.")
    gh("release","upload",tag,*[str(p) for p in files.values()],"--repo",repo,"--clobber")
    draft=releases(repo).get(tag)
    if not draft or not draft.get("draft"):raise RuntimeError("Draft state changed during upload.")
    verify_assets(draft,files)
    gh("release","edit",tag,"--repo",repo,"--draft=false","--latest")
    final=releases(repo).get(tag)
    if not final or final.get("draft") or final.get("prerelease"):
        raise RuntimeError("Release publication could not be verified.")
    verify_assets(final,files)
    print(f"Published {tag}: https://github.com/{repo}/releases/tag/{tag}")

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="op",required=True)
    s=sub.add_parser("prepare")
    s.add_argument("--bump",choices=("auto","patch","minor","major"),default="auto")
    s=sub.add_parser("apply")
    s.add_argument("version")
    s=sub.add_parser("publish")
    s.add_argument("version")
    s.add_argument("artifact_dir")
    a=p.parse_args()
    if a.op=="prepare":prepare(a.bump)
    elif a.op=="apply":apply_version(ROOT,a.version)
    else:publish(a.version,a.artifact_dir)

if __name__=="__main__":main()
