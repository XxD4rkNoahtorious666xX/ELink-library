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
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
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

class NoRedirect(HTTPRedirectHandler):
    # Never forward the GitHub token to a different host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def api(repo, method, endpoint, *, payload=None, asset=None):
    """Use the release REST API and return its JSON response."""
    if repo.casefold()!=REPO.casefold():
        raise RuntimeError("Wrong repository for E-Link publication.")
    if not endpoint.startswith("releases"):
        raise ValueError("Unexpected GitHub API endpoint.")
    host="uploads.github.com" if asset is not None else "api.github.com"
    url=f"https://{host}/repos/{repo}/{endpoint}"
    headers={
        "Authorization":f"Bearer {os.environ['GH_TOKEN']}",
        "Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28",
        "User-Agent":"E-Link-Auto-Release",
    }
    data=None
    if asset is not None:
        url+="?"+urlencode({"name":asset.name})
        data=asset.read_bytes()
        headers["Content-Type"]="application/octet-stream"
    elif payload is not None:
        data=json.dumps(payload).encode("utf-8")
        headers["Content-Type"]="application/json"
    request=Request(url,data=data,headers=headers,method=method)
    try:
        with build_opener(NoRedirect()).open(request,timeout=120) as response:
            raw=response.read()
    except HTTPError as e:
        # Don't expose credentials or request headers in CI logs.
        try:
            detail=json.loads(e.read()).get("message","")
        except (ValueError,AttributeError):
            detail=""
        raise RuntimeError(f"GitHub API {method} {endpoint}: HTTP {e.code} {detail}") from None
    except URLError:
        raise RuntimeError(f"Connection failed for GitHub API {method} {endpoint}.") from None
    return json.loads(raw) if raw else None

def release_id(release):
    value=release.get("id") if isinstance(release,dict) else None
    if type(value) is not int or value<=0:
        raise RuntimeError("GitHub did not return a valid release/asset ID.")
    return value

def confirm_draft(release,tag,marker,files,expected_id=None):
    rid=release_id(release)
    if (expected_id is not None and rid!=expected_id) or release.get("tag_name")!=tag or release.get("draft") is not True:
        raise RuntimeError("Release is not the expected draft; refusing to modify it.")
    if marker not in (release.get("body") or "").splitlines():
        raise RuntimeError("Draft is not owned by this source; refusing to modify it.")
    if set(a["name"] for a in release.get("assets",[]))-set(files):
        raise RuntimeError("Draft contains unexpected assets; refusing to modify it.")
    return rid

def asset_matches(asset,path):
    digest=asset.get("digest")
    return (asset.get("state")=="uploaded" and asset.get("size")==path.stat().st_size
            and isinstance(digest,str) and digest.lower()=="sha256:"+sha256(path))

def publish_draft(repo,tag,version,marker,files,existing):
    if existing is None:
        draft=api(repo,"POST","releases",payload={
            "tag_name":tag,
            "name":f"Elektra E-Link {version}",
            "body":f"{marker}\n\nCompiled Python wheels and versioned C++/Python source.",
            "draft":True,
            "prerelease":False,
            "generate_release_notes":False,
        })
        rid=confirm_draft(draft,tag,marker,files)
        print(f"Created draft release ID {rid} for {tag}.",flush=True)
    else:
        rid=confirm_draft(existing,tag,marker,files)
        print(f"Resuming draft release ID {rid} for {tag}.",flush=True)
    endpoint=f"releases/{rid}"

    # Use the numeric ID directly, including when GitHub temporarily omits
    # a new draft from the tag-based release listing.
    def read_draft():
        result=api(repo,"GET",endpoint)
        confirm_draft(result,tag,marker,files,rid)
        return result

    for name,path in sorted(files.items()):
        draft=read_draft()
        previous=next((a for a in draft.get("assets",[]) if a["name"]==name),None)
        if previous:
            if asset_matches(previous,path):
                print(f"Already uploaded: {name}",flush=True)
                continue
            # Only replace known-name assets in the confirmed owned draft.
            api(repo,"DELETE",f"releases/assets/{release_id(previous)}")
        uploaded=api(repo,"POST",endpoint+"/assets",asset=path)
        if uploaded.get("name")!=name or uploaded.get("state")!="uploaded" or uploaded.get("size")!=path.stat().st_size:
            raise RuntimeError(f"GitHub did not confirm upload: {name}")
        if uploaded.get("digest") and not asset_matches(uploaded,path):
            raise RuntimeError(f"Uploaded asset hash mismatch: {name}")
        print(f"Uploaded: {name}",flush=True)
    draft=read_draft()
    verify_assets(draft,files)
    final=api(repo,"PATCH",endpoint,payload={"draft":False,"make_latest":"true"})
    if (release_id(final)!=rid or final.get("tag_name")!=tag or
            final.get("draft") is not False or final.get("prerelease") is not False):
        raise RuntimeError("Release publication could not be verified.")
    verify_assets(final,files)
    print(f"Published {tag}: https://github.com/{repo}/releases/tag/{tag}")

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
    publish_draft(repo,tag,version,marker,files,existing)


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
