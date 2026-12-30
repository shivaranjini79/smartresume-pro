import html
import json
import os
import re
import sqlite3
from datetime import datetime
from flask import Flask, redirect, request, url_for

app = Flask(__name__)
DB_NAME = os.getenv("DB_PATH", "resume.db")

_db_dir = os.path.dirname(os.path.abspath(DB_NAME))
if _db_dir:
    os.makedirs(_db_dir, exist_ok=True)

DEFAULT_PRESET_SKILLS = [
    "Python", "SQL", "Java", "C", "C++", "HTML", "CSS", "JavaScript", "TypeScript",
    "Flask", "Django", "FastAPI", "React", "Node.js", "REST API",
    "SQLite", "MySQL", "PostgreSQL", "MongoDB",
    "Git & GitHub", "Docker", "Linux", "AWS", "Azure",
    "Data Analysis", "Pandas", "NumPy", "Excel", "Power BI", "Tableau", "Machine Learning",
    "OCR QA", "Prompt Engineering", "Agile / Scrum",
    "Communication", "Problem Solving", "Teamwork", "Time Management",
]

TEMPLATES = [
    ("classic", "Classic Blue (IT / General)"),
    ("minimal", "Minimal Black (ATS Standard)"),
    ("executive", "Executive Serif (Corporate)"),
    ("slate", "Slate Corporate (MNC Ready)"),
    ("steel", "Steel Gray (Operations)"),
    ("navy", "Navy Consulting (Big 4 Style)"),
    ("modern", "Modern Dark Header (Startup)"),
    ("sidebar", "Tech Sidebar Strip (Full-Stack)"),
    ("emerald", "Emerald Clean (Fresher Tech)"),
    ("terminal", "Terminal Mint (Developer)"),
    ("indigo", "Cloud Indigo (SaaS / Cloud)"),
    ("cyan", "DevOps Cyan (Infra / SRE)"),
    ("purple", "Royal Purple Gradient (Product)"),
    ("coral", "Coral Studio (UI / UX)"),
    ("amber", "Sunset Amber (Growth / Marketing)"),
    ("rose", "Rose Editorial (Content / Brand)"),
    ("magenta", "Magenta Bold (Creative Lead)"),
    ("forest", "Forest Banking (Finance)"),
    ("burgundy", "Burgundy Legal (Compliance)"),
    ("bronze", "Bronze Analyst (BI / Data)"),
    ("ivory", "Academic Ivory (Research / MS)"),
    ("swiss", "Monochrome Swiss (Design System)"),
]
VALID_TEMPLATES = {k for k, _ in TEMPLATES}

FIELDS = (
    "name", "role_title", "email", "phone", "location",
    "linkedin", "github", "portfolio", "summary", "experience",
    "education", "projects", "certifications", "achievements",
    "workshops", "leadership", "languages", "skills",
    "declaration", "template",
)

STOPWORDS = {
    "and", "the", "for", "with", "from", "that", "this", "are", "you", "your",
    "our", "will", "have", "has", "can", "all", "into", "using", "used", "use",
    "work", "role", "team", "job", "years", "year", "experience", "strong",
    "good", "ability", "knowledge", "skills", "required", "preferred", "plus",
    "etc", "via", "per", "about", "who", "they", "them", "their", "or", "an",
    "a", "to", "of", "in", "on", "at", "by", "as", "be", "is", "it",
}


def init_db():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("""CREATE TABLE IF NOT EXISTS resumes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, role_title TEXT DEFAULT '', email TEXT NOT NULL,
        phone TEXT DEFAULT '', location TEXT DEFAULT '', linkedin TEXT DEFAULT '',
        github TEXT DEFAULT '', portfolio TEXT DEFAULT '', summary TEXT DEFAULT '',
        experience TEXT DEFAULT '', education TEXT DEFAULT '', projects TEXT DEFAULT '',
        certifications TEXT DEFAULT '', achievements TEXT DEFAULT '',
        workshops TEXT DEFAULT '', leadership TEXT DEFAULT '',
        languages TEXT DEFAULT '', skills TEXT NOT NULL,
        declaration TEXT DEFAULT '', template TEXT DEFAULT 'classic',
        created_at TEXT DEFAULT '', jd_text TEXT DEFAULT ''
    )""")
    cols = {c[1] for c in conn.execute("PRAGMA table_info(resumes)").fetchall()}
    for col, ctype in [
        ("role_title", "TEXT DEFAULT ''"), ("location", "TEXT DEFAULT ''"),
        ("linkedin", "TEXT DEFAULT ''"), ("github", "TEXT DEFAULT ''"),
        ("portfolio", "TEXT DEFAULT ''"), ("experience", "TEXT DEFAULT ''"),
        ("certifications", "TEXT DEFAULT ''"), ("achievements", "TEXT DEFAULT ''"),
        ("workshops", "TEXT DEFAULT ''"), ("leadership", "TEXT DEFAULT ''"),
        ("languages", "TEXT DEFAULT ''"), ("declaration", "TEXT DEFAULT ''"),
        ("created_at", "TEXT DEFAULT ''"), ("jd_text", "TEXT DEFAULT ''"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE resumes ADD COLUMN {col} {ctype}")

    conn.execute("""CREATE TABLE IF NOT EXISTS preset_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        skill TEXT UNIQUE NOT NULL
    )""")
    for s in DEFAULT_PRESET_SKILLS:
        conn.execute("INSERT OR IGNORE INTO preset_skills (skill) VALUES (?)", (s,))
    conn.commit()
    conn.close()


init_db()


def safe_url(raw):
    val = (raw or "").strip()
    if not val:
        return ""
    return val if val.startswith(("http://", "https://")) else "https://" + val


def tokenize_terms(text):
    raw = re.findall(r"[a-zA-Z0-9+#.]{2,}", (text or "").lower())
    terms, seen = [], set()
    for t in raw:
        t = t.strip(".")
        if len(t) < 2 or t in STOPWORDS or t.isdigit():
            continue
        if t not in seen:
            seen.add(t)
            terms.append(t)
    return terms


def compute_ats_match(data, jd_text, preset_skills):
    jd = (jd_text or "").strip()
    if not jd:
        return None
    jd_lower = jd.lower()
    resume_blob = " ".join(
        str(data.get(k, ""))
        for k in (
            "role_title", "summary", "experience", "education",
            "projects", "certifications", "achievements", "workshops",
            "leadership", "skills",
        )
    ).lower()

    candidate_terms = []
    for s in preset_skills:
        sl = s.lower()
        if re.search(r"(?<![a-z0-9])" + re.escape(sl) + r"(?![a-z0-9])", jd_lower):
            candidate_terms.append(s)

    seen_lower = {x.lower() for x in candidate_terms}
    for tok in tokenize_terms(jd):
        if tok not in seen_lower:
            candidate_terms.append(tok)
            seen_lower.add(tok)
        if len(candidate_terms) >= 24:
            break

    if not candidate_terms:
        return {"score": 0, "matched": [], "missing": []}

    matched, missing = [], []
    for term in candidate_terms:
        tl = term.lower()
        found = bool(re.search(r"(?<![a-z0-9])" + re.escape(tl) + r"(?![a-z0-9])", resume_blob))
        (matched if found else missing).append(term)

    return {"score": round((len(matched) / len(candidate_terms)) * 100), "matched": matched[:16], "missing": missing[:16]}


HTML_PAGE = """<!DOCTYPE html><html><head><meta charset="UTF-8"><title>SmartResume Pro</title><style>
*{box-sizing:border-box;font-family:Arial,sans-serif}body{margin:0;background:#f3f4f6;color:#111827}
.topbar{background:#0f172a;color:#fff;padding:12px 24px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
.topbar .brand{font-weight:700;font-size:18px}.topbar .controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.topbar select,.topbar a,.topbar button{padding:7px 11px;border-radius:7px;border:none;font-size:13px;text-decoration:none;cursor:pointer}
.topbar select{background:#1e293b;color:#fff;border:1px solid #334155}
.topbar .btn-del{background:#dc2626;color:#fff}.topbar .btn-new{background:#2563eb;color:#fff}
.layout{display:grid;grid-template-columns:430px 1fr;gap:24px;max-width:1420px;margin:20px auto;padding:0 16px;align-items:start}
.panel,.resume{background:#fff;border-radius:12px;padding:24px;box-shadow:0 4px 16px rgba(0,0,0,.06)}
.panel{max-height:calc(100vh - 90px);overflow-y:auto;position:sticky;top:16px}
.grp{margin-top:16px;padding-top:12px;border-top:1px solid #e5e7eb;font-size:12px;font-weight:700;text-transform:uppercase;color:#4b5563}
.grp:first-child{margin-top:0;padding-top:0;border-top:none}
label{display:block;font-size:13px;font-weight:600;margin-top:10px}
input,textarea,select{width:100%;padding:8px 10px;margin-top:4px;border:1px solid #d1d5db;border-radius:8px;font-size:13.5px;background:#fff}
textarea{line-height:1.45;resize:vertical}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.skill-row{display:flex;gap:8px;margin-top:4px}.skill-row select,.skill-row input{flex:1;margin-top:0}
.add-btn{margin-top:0;width:auto;padding:8px 12px;background:#374151;color:#fff;border:none;border-radius:8px;font-size:13px;cursor:pointer;white-space:nowrap}
.sample-btn{width:100%;padding:9px;margin-bottom:12px;border:1px dashed #2563eb;border-radius:8px;background:#eff6ff;color:#1d4ed8;font-size:13px;font-weight:600;cursor:pointer}
.btn-row{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:16px}
button.primary{width:100%;padding:11px;border:none;border-radius:8px;background:#2563eb;color:#fff;font-size:14px;font-weight:600;cursor:pointer}
button.secondary{width:100%;padding:11px;border:none;border-radius:8px;background:#1e293b;color:#fff;font-size:14px;font-weight:600;cursor:pointer}
.pdf-btn{background:#0f766e;color:#fff;border:none;border-radius:8px;padding:9px 16px;font-weight:600;cursor:pointer;flex-shrink:0}
.ats-box{margin-top:14px;padding:14px;border-radius:10px;background:#f8fafc;border:1px solid #cbd5e1}
.ats-score{font-size:22px;font-weight:700;color:#0f172a}
.chip{display:inline-flex;align-items:center;gap:4px;padding:4px 9px;border-radius:999px;font-size:12px;margin:4px 4px 0 0}
.chip-ok{background:#dcfce7;color:#166534}.chip-miss{background:#fee2e2;color:#991b1b}
.chip-add{background:#2563eb;color:#fff;border:none;border-radius:999px;padding:1px 7px;font-size:11px;cursor:pointer}
#resumePreview{min-height:280mm;display:flex;flex-direction:column}
.resume-top{display:flex;justify-content:space-between;align-items:start;gap:12px;padding-bottom:10px}
.resume-body{flex:1}
.resume h1{margin:0;font-size:25px}.role{font-size:14px;font-weight:600;color:#374151;margin-top:2px}
.meta,.links{color:#4b5563;font-size:12px;margin-top:4px;line-height:1.35}
.links a{color:inherit;margin-right:10px}
.section{margin-top:11px;break-inside:avoid;page-break-inside:avoid}.section h3{margin:0 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.06em}
.tag{display:inline-block;padding:3px 8px;border-radius:999px;font-size:11px;margin:0 4px 4px 0}.pre{white-space:pre-line;line-height:1.42;font-size:12.3px}
.decl{margin-top:10px;padding-top:6px;border-top:1px solid #e5e7eb;font-size:11px;color:#374151}
.tpl-classic .resume-top{border-bottom:2px solid #2563eb}.tpl-classic .section h3{color:#2563eb}.tpl-classic .tag{background:#eff6ff;color:#1d4ed8}
.tpl-minimal .resume-top{border-bottom:2px solid #111827}.tpl-minimal .section h3{color:#111827;border-bottom:1px solid #d1d5db;padding-bottom:3px}.tpl-minimal .tag{background:#f3f4f6;color:#111827;border:1px solid #d1d5db;border-radius:4px}
.tpl-executive,.tpl-executive *{font-family:Georgia,serif}.tpl-executive{border-top:5px solid #1f2937}.tpl-executive .resume-top{border-bottom:1px solid #1f2937}.tpl-executive .tag{background:#f9fafb;border:1px solid #9ca3af;border-radius:2px}
.tpl-slate .resume-top{border-bottom:3px solid #475569}.tpl-slate .section h3{color:#334155}.tpl-slate .tag{background:#f1f5f9;color:#1e293b;border-radius:6px}
.tpl-steel{border-top:6px solid #64748b}.tpl-steel .resume-top{border-bottom:1px solid #cbd5e1}.tpl-steel .section h3{color:#475569}.tpl-steel .tag{background:#e2e8f0;border-radius:4px}
.tpl-navy,.tpl-modern,.tpl-cyan,.tpl-purple,.tpl-amber,.tpl-magenta{padding:0;overflow:hidden}
.tpl-navy .resume-top{background:#1e3a8a;color:#fff;padding:16px 20px}.tpl-navy .role,.tpl-navy .meta,.tpl-navy .links{color:#dbeafe}.tpl-navy .resume-body{padding:12px 20px 16px}.tpl-navy .section h3{color:#1e3a8a}.tpl-navy .tag{background:#dbeafe;color:#1e3a8a;border-radius:4px}
.tpl-modern .resume-top{background:#0f172a;color:#fff;padding:16px 20px}.tpl-modern .role,.tpl-modern .meta,.tpl-modern .links{color:#cbd5e1}.tpl-modern .resume-body{padding:12px 20px 16px}.tpl-modern .section h3{color:#0f766e}.tpl-modern .tag{background:#ccfbf1;color:#115e59}
.tpl-sidebar{border-left:16px solid #1e293b}.tpl-sidebar .resume-top{border-bottom:2px dashed #64748b}.tpl-sidebar .section h3{background:#f1f5f9;padding:3px 7px;border-radius:4px;display:inline-block}.tpl-sidebar .tag{background:#1e293b;color:#fff;border-radius:6px}
.tpl-emerald .resume-top{border-left:6px solid #059669;padding-left:14px;border-bottom:1px solid #d1fae5}.tpl-emerald .section h3{color:#059669}.tpl-emerald .tag{background:#ecfdf5;color:#065f46;border:1px solid #a7f3d0}
.tpl-terminal{background:#f0fdf4;border:2px solid #16a34a}.tpl-terminal .resume-top{border-bottom:2px solid #16a34a}.tpl-terminal .section h3,.tpl-terminal .tag{color:#15803d;font-family:Consolas,monospace}.tpl-terminal .tag{background:#dcfce7;border-radius:4px}
.tpl-indigo .resume-top{border-bottom:3px solid #4f46e5}.tpl-indigo .section h3{color:#4338ca}.tpl-indigo .tag{background:#eef2ff;color:#3730a3}
.tpl-cyan .resume-top{background:#0e7490;color:#fff;padding:16px 20px}.tpl-cyan .role,.tpl-cyan .meta,.tpl-cyan .links{color:#cffafe}.tpl-cyan .resume-body{padding:12px 20px 16px}.tpl-cyan .section h3{color:#0e7490}.tpl-cyan .tag{background:#cffafe;color:#155e75;border-radius:6px}
.tpl-purple .resume-top{background:linear-gradient(135deg,#4c1d95,#7c3aed);color:#fff;padding:16px 20px}.tpl-purple .role,.tpl-purple .meta,.tpl-purple .links{color:#ede9fe}.tpl-purple .resume-body{padding:12px 20px 16px}.tpl-purple .section h3{color:#6d28d9}.tpl-purple .tag{background:#f5f3ff;color:#5b21b6}
.tpl-coral .resume-top{border-left:8px solid #f97316;padding-left:14px;border-bottom:1px solid #fed7aa}.tpl-coral .section h3{color:#ea580c}.tpl-coral .tag{background:#fff7ed;color:#c2410c;border:1px solid #fdba74}
.tpl-amber .resume-top{background:linear-gradient(135deg,#b45309,#f59e0b);color:#fff;padding:16px 20px}.tpl-amber .role,.tpl-amber .meta,.tpl-amber .links{color:#fef3c7}.tpl-amber .resume-body{padding:12px 20px 16px}.tpl-amber .section h3{color:#b45309}.tpl-amber .tag{background:#fef3c7;color:#92400e}
.tpl-rose,.tpl-rose *{font-family:Georgia,serif}.tpl-rose .resume-top{border-bottom:2px solid #e11d48}.tpl-rose .section h3{color:#be123c}.tpl-rose .tag{background:#ffe4e6;color:#9f1239}
.tpl-magenta .resume-top{background:linear-gradient(135deg,#86198f,#db2777);color:#fff;padding:16px 20px}.tpl-magenta .role,.tpl-magenta .meta,.tpl-magenta .links{color:#fce7f3}.tpl-magenta .resume-body{padding:12px 20px 16px}.tpl-magenta .section h3{color:#a21caf}.tpl-magenta .tag{background:#fae8ff;color:#86198f}
.tpl-forest{border-top:6px solid #14532d}.tpl-forest .resume-top{border-bottom:2px solid #166534}.tpl-forest .section h3{color:#166534}.tpl-forest .tag{background:#dcfce7;color:#14532d;border-radius:3px}
.tpl-burgundy,.tpl-burgundy *{font-family:Georgia,serif}.tpl-burgundy .resume-top{border-bottom:3px solid #881337}.tpl-burgundy .section h3{color:#881337}.tpl-burgundy .tag{background:#ffe4e6;color:#881337;border-radius:2px}
.tpl-bronze .resume-top{border-left:6px solid #92400e;padding-left:14px;border-bottom:1px solid #fde68a}.tpl-bronze .section h3{color:#92400e}.tpl-bronze .tag{background:#fef3c7;color:#78350f;border-radius:4px}
.tpl-ivory,.tpl-ivory *{font-family:Georgia,serif}.tpl-ivory{background:#fffbeb;border:1px solid #e5e7eb}.tpl-ivory .resume-top{border-bottom:2px solid #374151}.tpl-ivory .tag{background:#f3f4f6;border-radius:2px}
.tpl-swiss{border:3px solid #000;border-radius:0}.tpl-swiss .resume-top{border-bottom:3px solid #000}.tpl-swiss .section h3{color:#000;background:#e5e5e5;padding:2px 6px;display:inline-block}.tpl-swiss .tag{background:#000;color:#fff;border-radius:0}
@page{size:A4;margin:5mm}
@media print{
  .topbar,.panel,.pdf-btn{display:none!important}
  html,body{background:#fff;margin:0;padding:0;width:210mm;height:297mm}
  .layout{display:block;margin:0;padding:0;max-width:none}
  .resume,#resumePreview{box-shadow:none;border-radius:0;width:100%;min-height:auto;margin:0;padding:3mm;zoom:0.82;break-inside:avoid;page-break-inside:avoid}
  .tpl-navy,#resumePreview.tpl-navy,.tpl-modern,#resumePreview.tpl-modern,.tpl-cyan,#resumePreview.tpl-cyan,.tpl-purple,#resumePreview.tpl-purple,.tpl-amber,#resumePreview.tpl-amber,.tpl-magenta,#resumePreview.tpl-magenta{padding:0}
}
</style></head><body>
<div class="topbar">
  <div class="brand">SmartResume Pro</div>
  <div class="controls">
    <form method="GET" style="margin:0;display:flex;gap:8px;align-items:center">
      <select name="id" onchange="this.form.submit()">__HISTORY_OPTIONS__</select>
    </form>
    <a class="btn-new" href="/?new=1">+ New Version</a>
    <a class="btn-new" style="background:#0f766e" href="/export.json">Export JSON</a>
    __DELETE_FORM__
  </div>
</div>
<div class="layout">
  <div class="panel">
    <button type="button" class="sample-btn" onclick="fillSampleDetails()">Fill Sample Detailed Structure</button>
    <form method="POST" action="__POST_ACTION__" id="resumeForm">
      <input type="hidden" name="save_mode" id="saveMode" value="new">
      <input type="hidden" name="current_id" value="__CURRENT_ID__">
      <div class="grp">Template & Target Role</div>
      <label>Choose PDF Template (22 Trending)</label>
      <select name="template" id="templateSelect" onchange="changeTemplate()">__TEMPLATE_OPTIONS__</select>
      <label>Target Role / Headline</label>
      <input type="text" name="role_title" id="role_title" value="__ROLE_TITLE__">
      <div class="grp">Personal Details</div>
      <label>Name *</label><input type="text" name="name" id="name" value="__NAME__" required>
      <div class="grid2">
        <div><label>Email *</label><input type="email" name="email" id="email" value="__EMAIL__" required></div>
        <div><label>Phone</label><input type="text" name="phone" id="phone" value="__PHONE__"></div>
      </div>
      <label>Location</label><input type="text" name="location" id="location" value="__LOCATION__">
      <div class="grp">Links</div>
      <div class="grid2">
        <div><label>LinkedIn</label><input type="text" name="linkedin" value="__LINKEDIN__"></div>
        <div><label>GitHub</label><input type="text" name="github" value="__GITHUB__"></div>
      </div>
      <label>Portfolio</label><input type="text" name="portfolio" value="__PORTFOLIO__">
      <div class="grp">Profile & Experience</div>
      <label>Career Summary</label><textarea name="summary" id="summary" rows="3">__SUMMARY__</textarea>
      <label>Experience / Internships</label><textarea name="experience" id="experience" rows="4">__EXPERIENCE__</textarea>
      <label>Education</label><textarea name="education" id="education" rows="3">__EDUCATION__</textarea>
      <label>Projects</label><textarea name="projects" id="projects" rows="4">__PROJECTS__</textarea>
      <div class="grp">Extra Resume Sections</div>
      <label>Certifications</label><textarea name="certifications" id="certifications" rows="2">__CERTIFICATIONS__</textarea>
      <label>Achievements & Awards</label><textarea name="achievements" id="achievements" rows="2">__ACHIEVEMENTS__</textarea>
      <label>Workshops & Events</label><textarea name="workshops" id="workshops" rows="2">__WORKSHOPS__</textarea>
      <label>Leadership & Extra-Curricular</label><textarea name="leadership" id="leadership" rows="2">__LEADERSHIP__</textarea>
      <label>Languages</label><input type="text" name="languages" id="languages" value="__LANGUAGES__">
      <label>Declaration</label><textarea name="declaration" id="declaration" rows="2">__DECLARATION__</textarea>
      <div class="grp">Credentials & Skills</div>
      <label>Preset Skills Dropdown (__PRESET_COUNT__ Skills)</label>
      <div class="skill-row">
        <select id="skillDropdown"><option value="">-- Select a skill --</option>__SKILL_OPTIONS__</select>
        <button type="button" class="add-btn" onclick="addSkill()">+ Add</button>
        <button type="button" class="add-btn" style="background:#991b1b" onclick="removePresetSkill()">Remove</button>
      </div>
      <label>Save New Preset Skill to DB</label>
      <div class="skill-row">
        <input type="text" id="newPresetInput" placeholder="e.g. Kubernetes, PowerQuery">
        <button type="button" class="add-btn" onclick="savePresetSkill()">Save Preset</button>
      </div>
      <label>Selected Skills *</label><input type="text" name="skills" id="skillsInput" value="__SKILLS__" required>
      <div class="grp">ATS / JD Keyword Matcher</div>
      <label>Paste Job Description (JD)</label>
      <textarea name="jd_text" rows="3" placeholder="Paste target job description here...">__JD_TEXT__</textarea>
      __ATS_BLOCK__
      <div class="btn-row">
        <button type="submit" class="primary" onclick="document.getElementById('saveMode').value='new'">Save as New Version</button>
        __UPDATE_BTN__
      </div>
    </form>
  </div>
  <div class="resume tpl-__TEMPLATE__" id="resumePreview">
    <div class="resume-top">
      <div>
        <h1>__NAME__</h1>__ROLE_BLOCK__<div class="meta">__META__</div>__LINKS_BLOCK__
      </div>
      <button type="button" class="pdf-btn" onclick="window.print()">Download PDF</button>
    </div>
    <div class="resume-body">
      __SUMMARY_BLOCK____EXPERIENCE_BLOCK____EDUCATION_BLOCK____PROJECTS_BLOCK____CERTIFICATIONS_BLOCK____ACHIEVEMENTS_BLOCK____WORKSHOPS_BLOCK____LEADERSHIP_BLOCK__
      <div class="section"><h3>Skills</h3><div>__SKILL_TAGS__</div></div>__LANGUAGES_BLOCK____DECLARATION_BLOCK__
    </div>
  </div>
</div>
<script>
function addSkillToInput(v){
  const inp=document.getElementById("skillsInput");
  const cur=inp.value.split(",").map(s=>s.trim()).filter(Boolean);
  if(!cur.some(x=>x.toLowerCase()===v.toLowerCase())){cur.push(v);inp.value=cur.join(", ")}
}
function addSkill(){
  const dd=document.getElementById("skillDropdown"),v=dd.value.trim();
  if(!v)return;addSkillToInput(v);dd.value="";
}
function changeTemplate(){
  document.getElementById("resumePreview").className="resume tpl-"+document.getElementById("templateSelect").value;
}
function fillSampleDetails(){
  if(!confirm("Fill empty fields with a detailed sample resume structure?")) return;
  const setIfEmpty = (id, val) => { const el=document.getElementById(id); if(el && !el.value.trim()) el.value=val; };
  setIfEmpty("summary", "Detail-oriented IT graduate experienced in Python, SQL, Flask, and OCR data QA with hands-on internship and project execution.");
  setIfEmpty("experience", "Role — Company | Duration\\n• Built and maintained data/web workflows with measurable accuracy.");
  setIfEmpty("education", "B.Tech in Information Technology — College (Year – Year) | CGPA / %");
  setIfEmpty("projects", "SmartResume Pro — Multi-version ATS resume builder with 22 templates & SQLite backup.");
  setIfEmpty("certifications", "• Cloud Computing & Distributed Systems\\n• AI / Python Foundations");
  setIfEmpty("achievements", "• National coding & math competition participant.");
  setIfEmpty("workshops", "• Technical symposium & developer community sessions.");
  setIfEmpty("leadership", "• Peer code/QA review coordinator.");
  setIfEmpty("languages", "English, Tamil");
  setIfEmpty("declaration", "I hereby declare that the above information is true and accurate.");
}
async function savePresetSkill(){
  const inp=document.getElementById("newPresetInput"),skill=inp.value.trim();
  if(!skill)return;
  const res=await fetch("/presets/add",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({skill})});
  if(res.ok){location.reload();}
}
async function removePresetSkill(){
  const dd=document.getElementById("skillDropdown"),skill=dd.value.trim();
  if(!skill)return;
  const res=await fetch("/presets/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({skill})});
  if(res.ok){location.reload();}
}
</script></body></html>"""


def get_preset_skills(conn):
    rows = conn.execute("SELECT skill FROM preset_skills ORDER BY skill COLLATE NOCASE ASC").fetchall()
    return [r[0] for r in rows]


@app.route("/presets/add", methods=["POST"])
def add_preset():
    payload = request.get_json(silent=True) or {}
    skill = (payload.get("skill") or "").strip()
    if not skill:
        return ("", 400)
    conn = sqlite3.connect(DB_NAME)
    conn.execute("INSERT OR IGNORE INTO preset_skills (skill) VALUES (?)", (skill,))
    conn.commit()
    conn.close()
    return ("", 204)


@app.route("/presets/delete", methods=["POST"])
def delete_preset():
    payload = request.get_json(silent=True) or {}
    skill = (payload.get("skill") or "").strip()
    if not skill:
        return ("", 400)
    conn = sqlite3.connect(DB_NAME)
    conn.execute("DELETE FROM preset_skills WHERE LOWER(skill) = LOWER(?)", (skill,))
    conn.commit()
    conn.close()
    return ("", 204)


@app.route("/export.json")
def export_json():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM resumes ORDER BY id DESC").fetchall()]
    conn.close()
    return app.response_class(
        response=json.dumps(rows, indent=2),
        status=200,
        mimetype="application/json",
        headers={"Content-Disposition": "attachment; filename=smartresume_backup.json"},
    )


@app.route("/delete/<int:resume_id>", methods=["POST"])
def delete_resume(resume_id):
    conn = sqlite3.connect(DB_NAME)
    conn.execute("DELETE FROM resumes WHERE id = ?", (resume_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("home"))


@app.route("/", methods=["GET", "POST"])
def home():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    if request.method == "POST":
        tpl = request.form.get("template", "classic").strip()
        if tpl not in VALID_TEMPLATES:
            tpl = "classic"
        jd_text = request.form.get("jd_text", "").strip()
        vals = [request.form.get(k, "").strip() for k in FIELDS[:-1]] + [tpl]
        save_mode = request.form.get("save_mode", "new")
        current_id = request.form.get("current_id", type=int)

        if save_mode == "update" and current_id:
            conn.execute(
                """UPDATE resumes SET
                    name=?, role_title=?, email=?, phone=?, location=?,
                    linkedin=?, github=?, portfolio=?, summary=?, experience=?,
                    education=?, projects=?, certifications=?, achievements=?,
                    workshops=?, leadership=?, languages=?, skills=?,
                    declaration=?, template=?, jd_text=?
                   WHERE id=?""",
                vals + [jd_text, current_id],
            )
            conn.commit()
            target_id = current_id
        else:
            conn.execute(
                """INSERT INTO resumes (
                    name, role_title, email, phone, location, linkedin, github, portfolio,
                    summary, experience, education, projects, certifications, achievements,
                    workshops, leadership, languages, skills, declaration, template,
                    created_at, jd_text
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                vals + [datetime.now().strftime("%Y-%m-%d %H:%M"), jd_text],
            )
            conn.commit()
            target_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.close()
        return redirect(url_for("home", id=target_id))

    preset_skills = get_preset_skills(conn)
    history = conn.execute("SELECT id, name, role_title, created_at FROM resumes ORDER BY id DESC LIMIT 25").fetchall()
    selected_id = request.args.get("id", type=int)
    is_new = request.args.get("new") == "1"
    current = None
    if not is_new:
        if selected_id:
            current = conn.execute("SELECT * FROM resumes WHERE id = ?", (selected_id,)).fetchone()
        if not current and history:
            current = conn.execute("SELECT * FROM resumes WHERE id = ?", (history[0]["id"],)).fetchone()
    conn.close()

    data = {k: "" for k in FIELDS}
    data.update({"name": "Your Name", "email": "you@example.com", "skills": "Python, SQL", "template": "classic"})
    jd_text = ""
    current_id = None
    if current:
        current_id = current["id"]
        for k in FIELDS:
            if k in current.keys() and current[k] is not None:
                data[k] = str(current[k])
        if "jd_text" in current.keys() and current["jd_text"] is not None:
            jd_text = str(current["jd_text"])

    tpl = data["template"] if data["template"] in VALID_TEMPLATES else "classic"
    e = lambda s: html.escape(s or "")

    history_opts = ['<option value="">-- Saved Versions --</option>']
    for r in history:
        sel = "selected" if current_id == r["id"] else ""
        stamp = f" [{r['created_at']}]" if r["created_at"] else ""
        lbl = f"#{r['id']} - {r['name']}" + (f" ({r['role_title']})" if r["role_title"] else "") + stamp
        history_opts.append(f'<option value="{r["id"]}" {sel}>{e(lbl)}</option>')

    delete_form = (
        f'<form method="POST" action="/delete/{current_id}" style="margin:0" onsubmit="return confirm(\'Delete?\')">'
        f'<button type="submit" class="btn-del">Delete</button></form>' if current_id else ""
    )
    update_btn = (
        '<button type="submit" class="secondary" onclick="document.getElementById(\'saveMode\').value=\'update\'">Update Current</button>'
        if current_id else ""
    )

    ats = compute_ats_match(data, jd_text, preset_skills)
    if ats:
        matched_html = "".join(f'<span class="chip chip-ok">{e(t)}</span>' for t in ats["matched"]) or "<em>None</em>"
        missing_html = "".join(
            f'<span class="chip chip-miss">{e(t)} <button type="button" class="chip-add" onclick="addSkillToInput({json.dumps(t)})">+ Add</button></span>'
            for t in ats["missing"]
        ) or "<em>None</em>"
        ats_block = (
            f'<div class="ats-box"><div class="ats-score">ATS Match: {ats["score"]}%</div>'
            f'<div style="margin-top:8px;font-size:12px;font-weight:700">Matched</div><div>{matched_html}</div>'
            f'<div style="margin-top:8px;font-size:12px;font-weight:700">Missing (click + Add if you know it)</div><div>{missing_html}</div></div>'
        )
    else:
        ats_block = ""

    meta = " • ".join(p for p in (e(data["email"]), e(data["phone"]), e(data["location"])) if p)
    links = [
        f'<a href="{e(u)}" target="_blank" rel="noopener">{lbl}</a>'
        for lbl, k in (("LinkedIn", "linkedin"), ("GitHub", "github"), ("Portfolio", "portfolio"))
        if (u := safe_url(data[k]))
    ]
    sec = lambda t, k: f"<div class='section'><h3>{t}</h3><div class='pre'>{e(data[k])}</div></div>" if (data[k] or "").strip() else ""
    langs = [x.strip() for x in data["languages"].split(",") if x.strip()]
    langs_block = (
        "<div class='section'><h3>Languages</h3><div>"
        + "".join(f"<span class='tag'>{e(x)}</span>" for x in langs)
        + "</div></div>"
        if langs else ""
    )
    decl_block = (
        f"<div class='decl'><strong>Declaration:</strong> {e(data['declaration'])}</div>"
        if (data["declaration"] or "").strip() else ""
    )

    page = HTML_PAGE
    for k, v in {
        "__POST_ACTION__": url_for("home"),
        "__CURRENT_ID__": str(current_id or ""),
        "__HISTORY_OPTIONS__": "".join(history_opts),
        "__DELETE_FORM__": delete_form,
        "__UPDATE_BTN__": update_btn,
        "__TEMPLATE_OPTIONS__": "".join(
            f'<option value="{k}" {"selected" if tpl == k else ""}>{e(lbl)}</option>'
            for k, lbl in TEMPLATES
        ),
        "__TEMPLATE__": tpl,
        "__NAME__": e(data["name"]), "__ROLE_TITLE__": e(data["role_title"]),
        "__ROLE_BLOCK__": f"<div class='role'>{e(data['role_title'])}</div>" if data["role_title"] else "",
        "__EMAIL__": e(data["email"]), "__PHONE__": e(data["phone"]), "__LOCATION__": e(data["location"]),
        "__LINKEDIN__": e(data["linkedin"]), "__GITHUB__": e(data["github"]), "__PORTFOLIO__": e(data["portfolio"]),
        "__META__": meta,
        "__LINKS_BLOCK__": f"<div class='links'>{' '.join(links)}</div>" if links else "",
        "__SUMMARY__": e(data["summary"]), "__EXPERIENCE__": e(data["experience"]),
        "__EDUCATION__": e(data["education"]), "__PROJECTS__": e(data["projects"]),
        "__CERTIFICATIONS__": e(data["certifications"]),
        "__ACHIEVEMENTS__": e(data["achievements"]),
        "__WORKSHOPS__": e(data["workshops"]),
        "__LEADERSHIP__": e(data["leadership"]),
        "__LANGUAGES__": e(data["languages"]),
        "__DECLARATION__": e(data["declaration"]),
        "__SKILLS__": e(data["skills"]),
        "__JD_TEXT__": e(jd_text),
        "__ATS_BLOCK__": ats_block,
        "__PRESET_COUNT__": str(len(preset_skills)),
        "__SKILL_OPTIONS__": "".join(f'<option value="{e(s)}">{e(s)}</option>' for s in preset_skills),
        "__SKILL_TAGS__": "".join(f'<span class="tag">{e(s.strip())}</span>' for s in data["skills"].split(",") if s.strip()),
        "__SUMMARY_BLOCK__": sec("Career Summary", "summary"),
        "__EXPERIENCE_BLOCK__": sec("Experience & Internships", "experience"),
        "__EDUCATION_BLOCK__": sec("Education", "education"),
        "__PROJECTS_BLOCK__": sec("Projects", "projects"),
        "__CERTIFICATIONS_BLOCK__": sec("Certifications & Courses", "certifications"),
        "__ACHIEVEMENTS_BLOCK__": sec("Achievements & Awards", "achievements"),
        "__WORKSHOPS_BLOCK__": sec("Workshops & Events", "workshops"),
        "__LEADERSHIP_BLOCK__": sec("Leadership & Extra-Curricular", "leadership"),
        "__LANGUAGES_BLOCK__": langs_block,
        "__DECLARATION_BLOCK__": decl_block,
    }.items():
        page = page.replace(k, v)
    return page


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
