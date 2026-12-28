"""Offline verification; no real GitHub API or account needed."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

script=Path(__file__).resolve().parents[1]/"scripts"/"auto_release.py"
spec=importlib.util.spec_from_file_location("elink_auto_release",script)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def write_metadata(root):
    (root/"pyproject.toml").write_text('[build-system]\nrequires=["setuptools"]\n\n[project]\nname="elink"\nversion = "0.2.0" # current\n[tool.pytest.ini_options]\nversion = "8.0.0"\n',encoding="utf-8")
    (root/"CMakeLists.txt").write_text("project(ElektraELink VERSION 0.2.0 LANGUAGES CXX)\n",encoding="utf-8")
    (root/"library.json").write_text('{"name":"Elektra-ELink","version":"0.2.0"}\n',encoding="utf-8")
    (root/"library.properties").write_text("name=Elektra ELink\nversion=0.2.0\n",encoding="utf-8")

class VersionTests(unittest.TestCase):
    def test_bump(self):
        self.assertEqual(mod.choose_version("0.2.0",[],"patch"),"0.2.0")
        self.assertEqual(mod.choose_version("0.2.0",["0.2.10","0.2.9"],"patch"),"0.2.11")
        self.assertEqual(mod.choose_version("0.2.0",["0.2.3"],"minor"),"0.3.0")
        self.assertEqual(mod.choose_version("0.2.0",["0.2.3"],"major"),"1.0.0")
        self.assertEqual(mod.choose_version("2.0.0",["0.2.3"],"patch"),"2.0.0")
        self.assertEqual(mod.auto_bump("minor: new feature\n"),"minor")
        self.assertEqual(mod.auto_bump("major: breaking change"),"major")
        self.assertEqual(mod.auto_bump("fix docs"),"patch")
    def test_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            write_metadata(root)
            mod.apply_version(root,"0.3.1")
            self.assertEqual(mod.base_version(root),"0.3.1")
            self.assertIn('version = "8.0.0"',(root/"pyproject.toml").read_text())
            self.assertEqual(json.loads((root/"library.json").read_text())["version"],"0.3.1")
            self.assertIn("VERSION 0.3.1",(root/"CMakeLists.txt").read_text())
            self.assertIn("version=0.3.1",(root/"library.properties").read_text())
    def test_invalid_metadata_preserves_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            write_metadata(root)
            original=(root/"pyproject.toml").read_bytes()
            (root/"library.properties").write_text("no_version=true")
            with self.assertRaises(ValueError):mod.apply_version(root,"0.3.1")
            self.assertEqual((root/"pyproject.toml").read_bytes(),original)
    def test_pr_does_not_call_github(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);write_metadata(root)
            output=root/"out"
            with patch.dict(os.environ,{"GITHUB_REF":"refs/pull/1/merge","GITHUB_OUTPUT":str(output)}),patch.object(mod,"base_version",return_value="0.2.0"),patch.object(mod,"gh") as gh:
                mod.prepare("auto")
            gh.assert_not_called()
            self.assertIn("version=0.2.0",output.read_text())
    def test_skip_published_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"out"
            with patch.dict(os.environ,{"GITHUB_REF":"refs/heads/main","GITHUB_OUTPUT":str(out)}),patch.object(mod,"base_version",return_value="0.2.0"),patch.object(mod,"validate_context",return_value=("repo","source")),patch.object(mod,"remote_main",return_value="source"),patch.object(mod,"releases",return_value={"v0.2.1":{"draft":False}}),patch.object(mod,"tags",return_value=["v0.2.1"]),patch.object(mod,"matches_source",return_value=True):
                mod.prepare("auto")
            self.assertIn("skip=true",out.read_text())
    def test_resume_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"out"
            with patch.dict(os.environ,{"GITHUB_REF":"refs/heads/main","GITHUB_OUTPUT":str(out)}),patch.object(mod,"base_version",return_value="0.2.0"),patch.object(mod,"validate_context",return_value=("repo","source")),patch.object(mod,"remote_main",return_value="source"),patch.object(mod,"releases",return_value={"v0.2.1":{"draft":True}}),patch.object(mod,"tags",return_value=["v0.2.1"]),patch.object(mod,"matches_source",return_value=True):
                mod.prepare("auto")
            self.assertEqual(out.read_text(),"version=0.2.1\nskip=false\n")

class ArtifactTests(unittest.TestCase):
    def setup_artifacts(self,root,version):
        artifacts=root/"artifacts"
        for platform in ("Windows","Linux"):
            for py in ("3.9","3.10","3.11","3.12","3.13"):
                if platform=="Linux" and py=="3.9":continue
                d=artifacts/f"elink-{platform}-py{py}";d.mkdir(parents=True)
                wheel=d/f"elink-{version}-cp{py.replace('.','')}-cp{py.replace('.','')}-{platform.lower()}.whl"
                with ZipFile(wheel,"w") as z:z.writestr(f"elink-{version}.dist-info/METADATA",f"Name: elink\nVersion: {version}\n")
        return artifacts
    def test_collect_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            files=mod.collect_wheels(self.setup_artifacts(root,"0.3.0"),"0.3.0",root/"out")
            self.assertEqual(len(files),9)
            assets=[dict(name=name,size=p.stat().st_size,state="uploaded",digest="sha256:"+mod.sha256(p)) for name,p in files.items()]
            mod.verify_assets({"assets":assets},files)
            assets[0]["size"]+=1
            with self.assertRaises(ValueError):mod.verify_assets({"assets":assets},files)
    def test_missing_matrix_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=self.setup_artifacts(root,"0.3.0")
            import shutil
            shutil.rmtree(a/"elink-Windows-py3.12")
            with self.assertRaises(ValueError):mod.collect_wheels(a,"0.3.0",root/"out")
    def test_wrong_wheel_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=self.setup_artifacts(root,"0.3.0")
            with self.assertRaises(ValueError):mod.collect_wheels(a,"0.3.1",root/"out")

class PublishTests(unittest.TestCase):
    tag="v0.2.1"
    marker="ELink-Source: "+"a"*40

    def test_id_based_publish_and_resume(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            files={}
            for name in ("first.whl","second.zip","SHA256SUMS.txt"):
                path=Path(tmp)/name
                path.write_bytes(name.encode())
                files[name]=path
            release=dict(id=451,tag_name=self.tag,draft=True,prerelease=False,
                         body=self.marker,assets=[])
            calls=[]
            def fake(repo,method,endpoint,*,payload=None,asset=None):
                calls.append((method,endpoint))
                if method=="POST" and endpoint=="releases":
                    self.assertEqual(payload["tag_name"],self.tag)
                    self.assertTrue(payload["draft"])
                    self.assertIn(self.marker,payload["body"].splitlines())
                    return copy.deepcopy(release)
                if method=="GET":
                    self.assertEqual(endpoint,"releases/451")
                elif method=="POST":
                    self.assertEqual(endpoint,"releases/451/assets")
                    item=dict(id=900+len(release["assets"]),name=asset.name,
                              size=asset.stat().st_size,state="uploaded",digest="sha256:"+mod.sha256(asset))
                    release["assets"].append(item)
                    return copy.deepcopy(item)
                elif method=="PATCH":
                    self.assertEqual(endpoint,"releases/451")
                    self.assertFalse(payload["draft"])
                    release["draft"]=False
                else:
                    self.fail(f"Unexpected method: {method} {endpoint}")
                return copy.deepcopy(release)
            with patch.object(mod,"api",side_effect=fake),patch.object(mod,"releases",side_effect=AssertionError("List must not be needed")):
                mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,files,None)
            self.assertFalse(release["draft"])
            self.assertEqual(len(release["assets"]),3)
            self.assertEqual(calls.count(("POST","releases")),1)
            release["draft"]=True
            calls.clear()
            with patch.object(mod,"api",side_effect=fake):
                mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,files,copy.deepcopy(release))
            self.assertFalse(release["draft"])
            self.assertFalse(any(method=="POST" for method,endpoint in calls))

    def test_unowned_or_published_release_refused(self):
        existing=dict(id=1,tag_name=self.tag,draft=True,body="other",assets=[])
        with patch.object(mod,"api") as api:
            with self.assertRaises(RuntimeError):
                mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,{},existing)
            existing.update(body=self.marker,draft=False)
            with self.assertRaises(RuntimeError):
                mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,{},existing)
            api.assert_not_called()

    def test_draft_changes_before_upload(self):
        existing=dict(id=1,tag_name=self.tag,draft=True,body=self.marker,assets=[])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.whl"
            path.write_bytes(b"wheel")
            with patch.object(mod,"api",return_value=dict(existing,draft=False)) as api:
                with self.assertRaises(RuntimeError):
                    mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,{path.name:path},existing)
                api.assert_called_once_with(mod.REPO,"GET","releases/1")

    def test_bad_asset_replaced_in_owned_draft(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.whl"
            path.write_bytes(b"wheel")
            item=dict(id=9,name=path.name,size=5,state="starter")
            existing=dict(id=1,tag_name=self.tag,draft=True,body=self.marker,prerelease=False,assets=[item])
            good=dict(item,state="uploaded",digest="sha256:"+mod.sha256(path))
            complete=dict(existing,assets=[good])
            with patch.object(mod,"api",side_effect=[existing,None,good,complete,dict(complete,draft=False)]) as api:
                mod.publish_draft(mod.REPO,self.tag,"0.2.1",self.marker,{path.name:path},existing)
                self.assertEqual(api.call_args_list[1].args,(mod.REPO,"DELETE","releases/assets/9"))

class GitTests(unittest.TestCase):
    def test_tag_snapshot_and_retry_without_main_commit(self):
        def git(cwd,*a):
            return subprocess.check_output(["git",*a],cwd=cwd,text=True,stderr=subprocess.STDOUT).strip()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);remote=root/"origin.git";work=root/"work"
            git(root,"init","--bare",str(remote))
            work.mkdir();git(work,"init","-b","main")
            git(work,"config","user.name","Test");git(work,"config","user.email","test@example.invalid")
            write_metadata(work)
            git(work,"add",".");git(work,"commit","-m","Source")
            original=git(work,"rev-parse","HEAD")
            git(work,"remote","add","origin",str(remote));git(work,"push","-u","origin","main")
            git(work,"checkout","--detach",original)
            with patch.object(mod,"ROOT",work),patch.object(mod,"git",side_effect=lambda *a:git(work,*a)):
                tag=mod.ensure_release_tag("0.2.1",original)
                self.assertEqual(tag,"v0.2.1")
                self.assertTrue(mod.matches_source(tag,original))
                self.assertIn('version = "0.2.1"',git(work,"show",f"{tag}:pyproject.toml"))
                self.assertEqual(git(work,"rev-parse","main"),original)
                self.assertEqual(git(work,"ls-remote","origin","refs/heads/main").split()[0],original)
                tagged=git(work,"rev-parse",f"{tag}^{{commit}}")
                git(work,"checkout","--detach",original)
                self.assertEqual(mod.ensure_release_tag("0.2.1",original),tag)
                self.assertEqual(git(work,"rev-parse",f"{tag}^{{commit}}"),tagged)

if __name__=="__main__":unittest.main()
