import mimetypes
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import CORS_ORIGINS, DATA_DIR, HOST, PORT, UPLOAD_DIR
from app.database import Base, engine, get_db
from app.models import Application, Job, User
from app.schemas import (
    ApplicationOut,
    AuthSuccess,
    JobCreate,
    JobOut,
    JobUpdate,
    LocationFilter,
    LoginBody,
    RegisterBody,
    UserPublic,
)
from app.security import create_access_token, decode_token, hash_password, verify_password

security = HTTPBearer(auto_error=False)

ALLOWED_CV_EXT = {".pdf", ".doc", ".docx"}
MAX_CV_BYTES = 10 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Job portal API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _job_to_out(job: Job, employer_email: str | None = None) -> JobOut:
    return JobOut(
        id=job.id,
        employer_id=job.employer_id,
        title=job.title,
        description=job.description,
        location=job.location,
        job_type=job.job_type,  # type: ignore[arg-type]
        created_at=job.created_at,
        employer_email=employer_email,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Not authenticated")
    user_id, _role = decode_token(credentials.credentials)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


@app.post("/register", response_model=AuthSuccess)
def register(body: RegisterBody, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        email=body.email.lower().strip(),
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user_id=user.id, role=user.role)
    return AuthSuccess(
        access_token=token,
        user=UserPublic(id=user.id, email=user.email, role=user.role),  # type: ignore[arg-type]
    )


@app.post("/login", response_model=AuthSuccess)
def login(body: LoginBody, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user_id=user.id, role=user.role)
    return AuthSuccess(
        access_token=token,
        user=UserPublic(id=user.id, email=user.email, role=user.role),  # type: ignore[arg-type]
    )


def _jobs_base_query() -> Select[tuple[Job, str | None]]:
    employer_email = User.email.label("employer_email")
    return select(Job, employer_email).join(User, Job.employer_id == User.id)


@app.get("/jobs", response_model=list[JobOut])
def list_jobs(
    q: str | None = None,
    location: LocationFilter | None = None,
    job_type: str | None = None,
    db: Session = Depends(get_db),
):
    """List jobs with optional filters.

    - **q**: free-text search across title and description
    - **location**: one of ``Jakarta``, ``Bogor``, ``Depok``
    - **job_type**: one of ``full_time``, ``part_time``, ``remote``
    """
    stmt = _jobs_base_query()
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(Job.title.ilike(term), Job.description.ilike(term)))
    if location is not None:
        # Use ilike so that values like "Jakarta Selatan" are also matched by "Jakarta"
        stmt = stmt.where(Job.location.ilike(f"%{location.value}%"))
    if job_type and job_type.strip():
        stmt = stmt.where(Job.job_type == job_type.strip())
    stmt = stmt.order_by(Job.created_at.desc())
    rows = db.execute(stmt).all()
    return [_job_to_out(job, email) for job, email in rows]


@app.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    row = db.execute(_jobs_base_query().where(Job.id == job_id)).first()
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    job, email = row
    return _job_to_out(job, email)


@app.post("/jobs", response_model=JobOut)
def create_job(body: JobCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="Only employers can post jobs")
    job = Job(
        employer_id=user.id,
        title=body.title,
        description=body.description,
        location=body.location,
        job_type=body.job_type,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _job_to_out(job, user.email)


@app.put("/jobs/{job_id}", response_model=JobOut)
def update_job(
    job_id: int,
    body: JobUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="Only employers can update jobs")
    job = db.get(Job, job_id)
    if not job or job.employer_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(job, k, v)
    db.commit()
    db.refresh(job)
    return _job_to_out(job, user.email)


@app.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="Only employers can delete jobs")
    job = db.get(Job, job_id)
    if not job or job.employer_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")
    db.delete(job)
    db.commit()
    return None


@app.post("/apply", response_model=ApplicationOut)
async def apply(
    job_id: int = Form(...),
    applicant_name: str = Form(...),
    applicant_email: str = Form(...),
    cv: UploadFile | None = File(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "job_seeker":
        raise HTTPException(status_code=403, detail="Only job seekers can apply")
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.employer_id == user.id:
        raise HTTPException(status_code=400, detail="Cannot apply to your own job")

    existing = db.scalar(
        select(Application.id).where(Application.job_id == job_id, Application.seeker_id == user.id)
    )
    if existing:
        raise HTTPException(status_code=400, detail="You have already applied to this job")

    cv_rel: str | None = None
    if cv and cv.filename:
        suffix = Path(cv.filename).suffix.lower()
        if suffix not in ALLOWED_CV_EXT:
            raise HTTPException(status_code=400, detail="CV must be PDF, DOC, or DOCX")
        data = await cv.read()
        if len(data) > MAX_CV_BYTES:
            raise HTTPException(status_code=400, detail="CV file too large")
        fname = f"{uuid.uuid4().hex}{suffix}"
        dest = UPLOAD_DIR / fname
        dest.write_bytes(data)
        cv_rel = str(dest.relative_to(DATA_DIR))

    app_row = Application(
        job_id=job_id,
        seeker_id=user.id,
        applicant_name=applicant_name.strip(),
        applicant_email=applicant_email.strip().lower(),
        cv_path=cv_rel,
    )
    db.add(app_row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if cv_rel:
            p = DATA_DIR / cv_rel
            if p.is_file():
                p.unlink()
        raise
    db.refresh(app_row)
    return ApplicationOut(
        id=app_row.id,
        job_id=app_row.job_id,
        seeker_id=app_row.seeker_id,
        applicant_name=app_row.applicant_name,
        applicant_email=app_row.applicant_email,
        cv_path=app_row.cv_path,
        created_at=app_row.created_at,
        job_title=job.title,
    )


@app.get("/applications", response_model=list[ApplicationOut])
def my_applications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "job_seeker":
        raise HTTPException(status_code=403, detail="Only job seekers have applications here")
    stmt = (
        select(Application, Job.title)
        .join(Job, Application.job_id == Job.id)
        .where(Application.seeker_id == user.id)
        .order_by(Application.created_at.desc())
    )
    rows = db.execute(stmt).all()
    return [
        ApplicationOut(
            id=a.id,
            job_id=a.job_id,
            seeker_id=a.seeker_id,
            applicant_name=a.applicant_name,
            applicant_email=a.applicant_email,
            cv_path=a.cv_path,
            created_at=a.created_at,
            job_title=title,
        )
        for a, title in rows
    ]


@app.get("/employer/jobs", response_model=list[JobOut])
def employer_jobs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="Only employers can list their jobs")
    jobs = db.scalars(select(Job).where(Job.employer_id == user.id).order_by(Job.created_at.desc())).all()
    return [_job_to_out(j, user.email) for j in jobs]


@app.get("/jobs/{job_id}/applications", response_model=list[ApplicationOut])
def job_applications(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "employer":
        raise HTTPException(status_code=403, detail="Only employers can view applicants")
    job = db.get(Job, job_id)
    if not job or job.employer_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")
    apps = (
        db.scalars(
            select(Application)
            .options(joinedload(Application.job))
            .where(Application.job_id == job_id)
            .order_by(Application.created_at.desc())
        )
        .unique()
        .all()
    )
    return [
        ApplicationOut(
            id=a.id,
            job_id=a.job_id,
            seeker_id=a.seeker_id,
            applicant_name=a.applicant_name,
            applicant_email=a.applicant_email,
            cv_path=a.cv_path,
            created_at=a.created_at,
            job_title=a.job.title if a.job else None,
        )
        for a in apps
    ]


def _safe_download_filename(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', "_", name).strip("._") or "cv"
    return cleaned[:200]


@app.get("/applications/{application_id}/cv")
def download_cv(
    application_id: int,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
):
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Not authenticated")
    user_id, _role = decode_token(credentials.credentials)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    app_row = db.get(Application, application_id)
    if not app_row or not app_row.cv_path:
        raise HTTPException(status_code=404, detail="CV not found")

    job = db.get(Job, app_row.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="CV not found")

    allowed = app_row.seeker_id == user.id
    if user.role == "employer" and job.employer_id == user.id:
        allowed = True
    if not allowed:
        raise HTTPException(status_code=403, detail="Not allowed to download this CV")

    path = DATA_DIR / app_row.cv_path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="CV file missing")

    media, _ = mimetypes.guess_type(path.name)
    filename = _safe_download_filename(f"cv-{application_id}{path.suffix}")
    return FileResponse(
        path,
        media_type=media or "application/octet-stream",
        filename=filename,
        content_disposition_type="attachment",
    )


def main():
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=True)


if __name__ == "__main__":
    main()
