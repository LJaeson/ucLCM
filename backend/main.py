from fastapi import Depends, FastAPI, Response, Request, Header, HTTPException, status, Query
import os
import uuid
from dotenv import load_dotenv
from sqlmodel import Field, Session, SQLModel, create_engine, select, func, desc
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi.middleware.cors import CORSMiddleware
# from sqlalchemy import func

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./checkins.db")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

ADDRESS = os.getenv("ADDRESS")
PEERLEADER_PASSWORD = os.getenv("PEERLEADER_PASSWORD")
IS_PRODUCTION = os.getenv("ENVIRONMENT") == "production"
WAITING_MINUTE = os.getenv("WAITING_MINUTE") == 30

PROGRAM_LABELS = {
    1: "Diploma",
    2: "Foundation Studies",
    3: "Academic English Program",
    4: "Pre-Masters",
    5: "Applied Degree"
}

HELP_TOPIC_LABELS = {
    "1": "Maths",
    "2": "Physics",
    "3": "Computing",
    "4": "Engineering",
    "5": "Commerce",
    "6": "Chemistry",
    "7": "Biology",
    "8": "Academic English",
    "9": "Architecture",
}

class CheckIn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    zid: str
    # name: str
    # program: int
    helps: str
    time: datetime
    signed: bool
    food: bool
    signature_token: str

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    zid: str
    name: str
    program: int
    total_signature: int
    current_signature: int
    total_attendance: int
    hoodies_collected: int

class Admin(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    name: str
    role: str
    expires_at: datetime

class Feedback(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    zid: str
    rating: int
    message: str | None
    message2: str | None
    message3: str | None
    time: datetime

engine = create_engine(DATABASE_URL)

SQLModel.metadata.create_all(engine)

def get_session():
    with Session(engine) as session:
        yield session


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",          
        "http://127.0.0.1:5173",
        "https://unswcollegestudyclub.com",       
        "http://192.168.0.7:5173",
        "http://10.4.192.67:5173",
        "https://azure.jaesonliang.com",
        f"{ADDRESS}"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# helper function
def get_current_time():
    return datetime.now(ZoneInfo("Australia/Sydney")).replace(tzinfo=None)

def find_user_by_session(request: Request, session: Session):
    session_id = request.cookies.get("session_id")
    if not session_id:
        print("unautho")
        return None
    
    statement = select(User).where(User.session_id == session_id)
    return session.exec(statement).first()

def find_user_by_zid(zid: str, session: Session):
    if not zid:
        return None
    
    statement = select(User).where(User.zid == zid)
    return session.exec(statement).first()

def find_record_by_user(user:User, session: Session):
    curr_time = get_current_time()
    statement = (
        select(CheckIn)
        .where(
            CheckIn.zid == user.zid, 
            func.date(CheckIn.time) == curr_time.date()
        )
        .order_by(desc(CheckIn.time))
    )
    return session.exec(statement).first() 

def find_record_by_zid(zid:str, session: Session):
    if not zid:
        return None
    curr_time = get_current_time()
    statement = (
        select(CheckIn)
        .where(
            CheckIn.zid == zid, 
            func.date(CheckIn.time) == curr_time.date()
        )
        .order_by(desc(CheckIn.time))
    )
    return session.exec(statement).first() 


def validate_admin_session(request: Request, session: Session, role: str | None = None):
    admin_session_id = request.cookies.get("admin_session_id")
    if not admin_session_id:
        raise HTTPException(status_code=401, detail="Unauthorized: Admin access required")

    leader_statement = select(Admin).where(Admin.session_id == admin_session_id)
    leader = session.exec(leader_statement).first()
    if not leader:
        raise HTTPException(status_code=401, detail="Unauthorized: Admin access invalid")

    curr_time = get_current_time()
    if curr_time > leader.expires_at:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    
    if role and leader.role != role:
        raise HTTPException(status_code=403, detail="Unauthorized: Insufficient permissions")

    return leader

def parse_selected_months(month: str | None):
    # the month filter accepts one month or a comma separated list, e.g. "2026-03,2026-04"
    if not month:
        return []

    selected_months = []
    for part in month.split(","):
        raw_month = part.strip()
        if not raw_month:
            continue
        try:
            normalised_month = datetime.strptime(raw_month, "%Y-%m").strftime("%Y-%m")
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid month format. Use YYYY-MM.") from error
        if normalised_month not in selected_months:
            selected_months.append(normalised_month)

    return sorted(selected_months)

def get_record_seconds_left_by_row(row: CheckIn):
    curr_time = get_current_time()

    target_time = row.time + timedelta(minutes=WAITING_MINUTE)
    time_left = target_time - curr_time

    return int(time_left.total_seconds())

@app.post("/checkin")
async def checkin(data: dict, response: Response ,session: Session = Depends(get_session)):
    # curr_time
    curr_time = get_current_time()

    raw_helps = data.get('helps', [])
    if isinstance(raw_helps, list):
        helps_string = ",".join(str(item) for item in raw_helps)
    else:
        helps_string = str(raw_helps)


    raw_zid = data['zid']
    # check if the user already checkin for today
    row = find_record_by_zid(raw_zid, session)
    new_session_id = str(uuid.uuid4())
    record = find_user_by_zid(raw_zid, session)

    if row and ((curr_time.hour < 17 and row.time.hour < 17) or (curr_time.hour >= 17 and row.time.hour >= 17)):
        # # old version, whcihhh just send the invalid reply to them
        # print(f"Failed: {raw_zid} has the record today at this session time")
        # raise HTTPException(
        #     status_code=status.HTTP_409_CONFLICT, 
        #     detail="You have already checked in for this session today."
        # )
    
        # new version, which just return the new session
        if record:
            record.session_id = new_session_id
            record.name = data['name']
            record.program = data.get('program', '')

            session.add(record)
            session.commit()

            response.set_cookie(
                key="session_id",
                value=new_session_id,
                max_age=60*60*24*365,
                httponly=True,
                samesite='lax',
                secure=IS_PRODUCTION,
            )

            return {"status": "success"}


        else:
            print(f"Secondary error: cannot find the user with existing checkin record with provided zid {raw_zid}")
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
                detail="internal error: 170701"
            ) 


    # if the student zid is already recorded, which means this student have been here before
    if record:
        print(f"have record for {record.zid}")

        record.session_id = new_session_id
        record.name = data['name']
        record.program = data.get('program', '')
        record.total_attendance += 1


    else:
        # generate new session id
        user_session = User(
            session_id=new_session_id, 
            zid=data['zid'], 
            name=data['name'],
            program=data.get('program', ''),
            total_signature=0,
            current_signature=0,
            total_attendance=1,
            hoodies_collected=0
        )
        session.add(user_session)

    # Create a new row in the database

    new_checkin = CheckIn(
        zid=data['zid'],
        # name=data['name'],
        # program=data.get('program', ''), # .get() prevents crashes if missing
        helps=helps_string,
        time=curr_time,
        signed=False,
        food=False,
        signature_token=uuid.uuid4().hex[:8]
    )
    session.add(new_checkin)

    session.commit()
    # session.refresh(new_checkin)

    response.set_cookie(
        key="session_id",
        value=new_session_id,
        max_age=60*60*24*365,
        httponly=True,
        samesite='lax',
        secure=IS_PRODUCTION,
    )


    print(f"Success: {new_checkin.zid} saved to DB with ID {new_checkin.id} with sessionid {new_session_id}")
    return {"status": "success"}


@app.post("/existcheckin")
async def existcheckin(data: dict, response: Response ,session: Session = Depends(get_session)):
    curr_time = get_current_time()

    raw_helps = data.get('helps', [])
    if isinstance(raw_helps, list):
        helps_string = ",".join(str(item) for item in raw_helps)
    else:
        helps_string = str(raw_helps)


    raw_zid = data['zid']

    # check if the user already checkin for today
    row = find_record_by_zid(raw_zid, session)
    if row and ((curr_time.hour < 17 and row.time.hour < 17) or (curr_time.hour >= 17 and row.time.hour >= 17)):
        print(f"Failed: {raw_zid} has the record today at this session time")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, 
            detail="You have already checked in for this session today."
        )

    # if the student zid is already recorded
    new_session_id = None
    user = find_user_by_zid(raw_zid, session)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, 
            detail="invalid session id, try clear cookies and try again!"
        )
    
    user.total_attendance+= 1

    session.add(user)

    # Create a new row in the database
    new_checkin = CheckIn(
        zid=data['zid'],
        helps=helps_string,
        time=curr_time,
        signed=False,
        food=False,
        signature_token=uuid.uuid4().hex[:8]
    )
    session.add(new_checkin)

    session.commit()
    # session.refresh(new_checkin)

    if new_session_id:
        response.set_cookie(
            key="session_id",
            value=new_session_id,
            max_age=60*60*24*365,
            httponly=True,
            samesite='lax',
            secure=IS_PRODUCTION,
        )

    print(f"Success: {new_checkin.zid} saved to DB with ID {new_checkin.id} with sessionid {new_session_id}")
    return {"status": "success"}



@app.get("/whoami")
async def get_user(request: Request, session: Session = Depends(get_session), zid: str | None = None):
    row = None
    user = None
    
    if not zid:
        # Check if the cookie exists
        user = find_user_by_session(request, session)
    else:
        validate_admin_session(request, session, 'Admin')
        user = find_user_by_zid(zid, session)

    if not user or user == None:
        return {"recorded": False}
    
    
    row = find_record_by_user(user, session)

    checkined = False
    curr_time = get_current_time()
    if row and ((curr_time.hour < 17 and row.time.hour < 17) or (curr_time.hour >= 17 and row.time.hour >= 17)):
        checkined = True

    return {
        "recorded": True,
        "checkined": checkined,
        "zid": user.zid,
        "name": user.name,
        "program": user.program,
        "current_signature": user.current_signature,
        "total_signature": user.total_signature
    }



@app.get("/qrcode")
async def get_qrcode(request: Request,  session: Session = Depends(get_session)):
    # user zid
    user = find_user_by_session(request, session)
    if not user:
        return {"error": "User not found"}
    
    row = find_record_by_user(user, session)
    if row is None:
        return {"error": "Time not found"}
    
    curr_time = get_current_time()
    seconds_left = get_record_seconds_left_by_row(row)

    if seconds_left <= 0:
        date_str = curr_time.strftime("%Y%m%d")
        random_str = row.signature_token
        scan_url = f"{ADDRESS}/admin/stamp/{user.zid}{date_str}{random_str}"
        
        return {
            "is_time": True,
            "qrcode": scan_url
        }

    return {
        "is_time": False,
        "rest_time": seconds_left
    }



@app.patch("/checkin/food")
async def collect_food(request: Request, session: Session = Depends(get_session)):
    user = find_user_by_session(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    row = find_record_by_user(user, session)
    if not row:
        raise HTTPException(status_code=404, detail="No check-in found for today")

    row.food = True
    session.add(row)
    session.commit()

    return {"status": "success", "message": "Food collected"}

@app.post("/feedback")
async def send_feedback(data: dict, request: Request, session: Session = Depends(get_session)):
    user = find_user_by_session(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    
    row = find_record_by_user(user, session)
    if row is None:
        raise HTTPException(status_code=401, detail="Todays record not found")
    
    # check if the time reach or not
    seconds_left = get_record_seconds_left_by_row(row)

    if seconds_left > 0:
        raise HTTPException(status_code=401, detail="Havn't reach the time")

    # check if this user already has submit the the feedback for this study session
    curr_time = get_current_time()

    statement = (
        select(Feedback)
        .where(
            Feedback.zid == user.zid, 
            func.date(Feedback.time) == curr_time.date()
        )
        .order_by(desc(Feedback.time))
    )

    row = session.exec(statement).first()
    if row and ((curr_time.hour < 17 and row.time.hour < 17) or (curr_time.hour >= 17 and row.time.hour >= 17)):
        return {"status": "fail", "message": "Already submit the feedback"}
    

    # Create a new row in the database
    new_feedback = Feedback(
        zid=user.zid,
        rating=data['rating'],
        message=data.get('message', None),
        message2=data.get('message2', None),
        message3=data.get('message3', None),
        time=curr_time,
    )

    session.add(new_feedback)

    session.commit()

    return {"status": "success"}


@app.get("/status/feedback")
async def feedback_status(request: Request, session: Session = Depends(get_session)):
    user = find_user_by_session(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    
    curr_time = get_current_time()

    statement = (
        select(Feedback)
        .where(
            Feedback.zid == user.zid, 
            func.date(Feedback.time) == curr_time.date()
        )
        .order_by(desc(Feedback.time))
    )

    row = session.exec(statement).first()
    if row and ((curr_time.hour < 17 and row.time.hour < 17) or (curr_time.hour >= 17 and row.time.hour >= 17)):
        return {"recorded": True}

    return {"recorded": False}
    


@app.get("/status/food")
async def food_status(request: Request, session: Session = Depends(get_session)):
    user = find_user_by_session(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    row = find_record_by_user(user, session)
    if not row:
        raise HTTPException(status_code=404, detail="No check-in found for today")

    return {"food": row.food}

@app.get("/status/stamps")
async def stamps_status(request: Request, session: Session = Depends(get_session)):
    user = find_user_by_session(request, session)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    
    if user.current_signature >= 20:
        row = find_record_by_user(user, session)
        if not row:
            return {"error": "user should at least have one record"}

        scan_url = f"{ADDRESS}/admin/redeem/{user.zid}{row.signature_token}"
        return {"finished": True, "count": user.current_signature, "qrcode": scan_url}
    else:
        return {"finished": False, "count": user.current_signature}



################################################################
######################### Admin Features #######################
################################################################

@app.post("/admin/login")
async def admin_login(data: dict, response: Response, session: Session = Depends(get_session)):
    if data.get("password") != PEERLEADER_PASSWORD:
        print(data.get("password"))
        print(PEERLEADER_PASSWORD)
        raise HTTPException(status_code=401, detail="Invalid admin password")
        
    leader_session_id = str(uuid.uuid4())

    curr_time = get_current_time()
    
    expiration_time = curr_time + timedelta(seconds=60 * 60 * 24 * 500)
    
    new_leader = Admin(
        session_id=leader_session_id,
        name=data.get("name", "Unknown Leader"),
        role= "Peer Leader",
        expires_at=expiration_time
    )
    session.add(new_leader)
    session.commit()
    
    response.set_cookie(
        key="admin_session_id",
        value=leader_session_id,
        # max_age=120,
        max_age=60 * 60 * 24 * 200, # 200 days
        httponly=True,
        samesite='lax',
        secure=IS_PRODUCTION,
    )
    
    return {"status": "success", "name": new_leader.name}

@app.get("/admin/checkAdmin")
async def admin_checkAdmin(
    request: Request,
    session: Session = Depends(get_session),
):
    validate_admin_session(request, session, "Admin")

@app.get("/admin/me")
async def admin_me(
    request: Request,
    session: Session = Depends(get_session),
):
    # the signed-in admin's own name, used to greet them on the dashboard
    leader = validate_admin_session(request, session)
    return {"name": leader.name, "role": leader.role}

@app.get("/admin/analytics")
async def admin_analytics(
    request: Request,
    month: str | None = Query(default=None, description="Optional month filter in YYYY-MM format, comma separated for several months"),
    timeInADay: str | None = Query(default=None, description="Optional, the string either 'afternoon' or 'evening'"),
    program: str | None = Query(default=None, description="Optional program label filter, e.g. 'Diploma'"),
    helpTopic: str | None = Query(default=None, description="Optional help topic label filter, e.g. 'Maths'"),
    session: Session = Depends(get_session),
):
    validate_admin_session(request, session, "Admin")

    users = session.exec(select(User)).all()
    all_checkins = session.exec(select(CheckIn)).all()

    selected_months = parse_selected_months(month)

    checkins = all_checkins
    if selected_months:
        checkins = [checkin for checkin in all_checkins if checkin.time.strftime("%Y-%m") in selected_months]

    if timeInADay:
        if timeInADay == 'afternoon':
            checkins = [checkin for checkin in checkins if 14 <= checkin.time.hour < 17]
        elif timeInADay == 'evening':
            checkins = [checkin for checkin in checkins if 17 <= checkin.time.hour < 20]
            

    user_by_zid = {user.zid: user for user in users}

    program_by_zid = {user.zid: PROGRAM_LABELS.get(user.program, "Unknown") for user in users}

    def get_topic_names(checkin: CheckIn) -> list[str]:
        helps_value = (checkin.helps or "").strip()
        topic_ids = [part.strip() for part in helps_value.split(",") if part.strip()]
        if not topic_ids:
            return ["No specific"]
        return [HELP_TOPIC_LABELS.get(topic_id, "Other") for topic_id in topic_ids]

    checkins_matching_program = (
        [checkin for checkin in checkins if program_by_zid.get(checkin.zid, "Unknown") == program]
        if program else checkins
    )
    checkins_matching_topic = (
        [checkin for checkin in checkins if helpTopic in get_topic_names(checkin)]
        if helpTopic else checkins
    )
    # each chart ignores its own filter so every bar stays visible for switching selection
    program_chart_checkins = checkins_matching_topic
    topic_chart_checkins = checkins_matching_program
    checkins = (
        [checkin for checkin in checkins_matching_program if helpTopic in get_topic_names(checkin)]
        if helpTopic else checkins_matching_program
    )

    attendance_by_program: dict[str, int] = {}
    attendance_by_month: dict[str, int] = {}
    help_topic_counts: dict[str, int] = {}

    for checkin in all_checkins:
        month_key = checkin.time.strftime("%Y-%m")
        attendance_by_month[month_key] = attendance_by_month.get(month_key, 0) + 1

    for checkin in program_chart_checkins:
        program_name = program_by_zid.get(checkin.zid, "Unknown")
        attendance_by_program[program_name] = attendance_by_program.get(program_name, 0) + 1

    for checkin in topic_chart_checkins:
        for topic_name in get_topic_names(checkin):
            help_topic_counts[topic_name] = help_topic_counts.get(topic_name, 0) + 1

    frequency_once = 0
    frequency_two_to_five = 0
    frequency_more_than_five = 0
    afternoon_checkins = 0
    noon_checkins = 0
    blockhouse_checkins = 0
    l5_checkins = 0
    attendance_count_by_student: dict[str, int] = {}

    for checkin in checkins:
        checkin_hour = checkin.time.hour
        checkin_weekday = checkin.time.weekday()
        attendance_count_by_student[checkin.zid] = attendance_count_by_student.get(checkin.zid, 0) + 1

        if 14 <= checkin_hour < 17:
            afternoon_checkins += 1
        elif 17 <= checkin_hour < 20:
            noon_checkins += 1

        if checkin_weekday in (0, 3) and 14 <= checkin_hour < 17:
            blockhouse_checkins += 1

        is_l5_evening = checkin_weekday in (0, 2, 3) and 17 <= checkin_hour < 20
        is_l5_tuesday = checkin_weekday == 1 and 14 <= checkin_hour < 20
        if is_l5_evening or is_l5_tuesday:
            l5_checkins += 1

    for total_attendance in attendance_count_by_student.values():
        if total_attendance <= 1:
            frequency_once += 1
        elif total_attendance <= 5:
            frequency_two_to_five += 1
        else:
            frequency_more_than_five += 1

    sorted_months = sorted(attendance_by_month.items())
    last_twelve_months = sorted_months[-12:]
    attendance_by_month_result = [
        {"month": month, "count": count}
        for month, count in last_twelve_months
    ]

    attendance_by_program_result = [
        {"name": name, "count": count}
        for name, count in sorted(attendance_by_program.items(), key=lambda item: item[1], reverse=True)
    ]

    help_topics_result = [
        {"name": name, "count": count}
        for name, count in sorted(help_topic_counts.items(), key=lambda item: item[1], reverse=True)
    ]

    top_attendees_result = [
        {
            "zid": zid,
            "name": user.name if (user := user_by_zid.get(zid)) else "Unknown",
            "sessions": sessions,
        }
        for zid, sessions in sorted(attendance_count_by_student.items(), key=lambda item: item[1], reverse=True)[:15]
    ]

    total_checkins = len(checkins)
    student_zids = set(attendance_count_by_student.keys())
    total_students = len(student_zids)
    total_signed = sum(1 for checkin in checkins if checkin.signed)
    total_food_collected = sum(1 for checkin in checkins if checkin.food)
    if selected_months or timeInADay or program or helpTopic:
        total_hoodies_collected = sum(user_by_zid[zid].hoodies_collected for zid in student_zids if zid in user_by_zid)
    else:
        total_hoodies_collected = sum(user.hoodies_collected for user in users)

    return {
        "selected_months": selected_months,
        "selected_program": program,
        "selected_help_topic": helpTopic,
        "summary": {
            "total_checkins": total_checkins,
            "total_students": total_students,
            "total_signed": total_signed,
            "total_food_collected": total_food_collected,
            "total_hoodies_collected": total_hoodies_collected,
            "average_attendance_per_student": round(total_checkins / total_students, 2) if total_students > 0 else 0,
        },
        "attendance_by_month": attendance_by_month_result,
        "attendance_by_program": attendance_by_program_result,
        "attendance_frequency": [
            {"name": "Once", "count": frequency_once},
            {"name": "2-5 times", "count": frequency_two_to_five},
            {"name": "More than 5 times", "count": frequency_more_than_five},
        ],
        "session_checkins": [
            {"name": "Afternoon (2-5pm)", "count": afternoon_checkins},
            {"name": "Evening (5-8pm)", "count": noon_checkins},
        ],
        "venue_checkins": [
            {"name": "Blockhouse", "count": blockhouse_checkins},
            {"name": "L5", "count": l5_checkins},
        ],
        "top_attendees": top_attendees_result,
        "help_topics": help_topics_result,
    }



@app.get("/admin/feedback")
async def admin_feedback(
    request: Request,
    month: str | None = Query(default=None, description="Optional month filter in YYYY-MM format, comma separated for several months"),
    timeInADay: str | None = Query(default=None, description="Optional, the string either 'afternoon' or 'evening'"),
    rating: int | None = Query(default=None, ge=1, le=5, description="Optional star rating filter, 1-5"),
    limit: int = Query(default=50, ge=1, le=200, description="How many feedback rows to return"),
    offset: int = Query(default=0, ge=0, description="How many feedback rows to skip"),
    session: Session = Depends(get_session),
):
    validate_admin_session(request, session, "Admin")

    all_feedback = session.exec(select(Feedback).order_by(desc(Feedback.time))).all()
    users = session.exec(select(User)).all()
    user_by_zid = {user.zid: user for user in users}

    selected_months = parse_selected_months(month)

    feedback_rows = all_feedback
    if selected_months:
        feedback_rows = [row for row in feedback_rows if row.time.strftime("%Y-%m") in selected_months]

    if timeInADay == 'afternoon':
        feedback_rows = [row for row in feedback_rows if 14 <= row.time.hour < 17]
    elif timeInADay == 'evening':
        feedback_rows = [row for row in feedback_rows if 17 <= row.time.hour < 20]

    # the rating chart and the summary ignore the rating filter so every bar stays visible for switching selection
    rating_counts = {star: 0 for star in range(1, 6)}
    for row in feedback_rows:
        if row.rating in rating_counts:
            rating_counts[row.rating] += 1

    rated_rows = [row for row in feedback_rows if row.rating in rating_counts]
    total_feedback = len(feedback_rows)
    average_rating = round(sum(row.rating for row in rated_rows) / len(rated_rows), 2) if rated_rows else 0

    def get_messages(row: Feedback) -> list[str]:
        return [message.strip() for message in (row.message, row.message2, row.message3) if message and message.strip()]

    total_with_comments = sum(1 for row in feedback_rows if get_messages(row))

    feedback_by_month: dict[str, list[int]] = {}
    for row in all_feedback:
        if row.rating not in rating_counts:
            continue
        month_key = row.time.strftime("%Y-%m")
        feedback_by_month.setdefault(month_key, []).append(row.rating)

    rating_by_month_result = [
        {
            "month": month_key,
            "count": len(ratings),
            "average": round(sum(ratings) / len(ratings), 2),
        }
        for month_key, ratings in sorted(feedback_by_month.items())[-12:]
    ]

    if rating:
        feedback_rows = [row for row in feedback_rows if row.rating == rating]

    page_rows = feedback_rows[offset:offset + limit]
    items = [
        {
            "id": row.id,
            "zid": row.zid,
            "name": user_by_zid[row.zid].name if row.zid in user_by_zid else "Unknown",
            "program": PROGRAM_LABELS.get(user_by_zid[row.zid].program, "Unknown") if row.zid in user_by_zid else "Unknown",
            "rating": row.rating,
            "message": row.message,
            "message2": row.message2,
            "message3": row.message3,
            "time": row.time.isoformat(),
            "session": "Afternoon (2-5pm)" if 14 <= row.time.hour < 17 else ("Evening (5-8pm)" if 17 <= row.time.hour < 20 else "Other"),
        }
        for row in page_rows
    ]

    return {
        "selected_months": selected_months,
        "selected_rating": rating,
        "summary": {
            "total_feedback": total_feedback,
            "average_rating": average_rating,
            "total_with_comments": total_with_comments,
            "response_rate_denominator": len(rated_rows),
        },
        "rating_distribution": [
            {"name": f"{star} star{'s' if star > 1 else ''}", "rating": star, "count": rating_counts[star]}
            for star in range(5, 0, -1)
        ],
        "rating_by_month": rating_by_month_result,
        "total_matching": len(feedback_rows),
        "limit": limit,
        "offset": offset,
        "items": items,
    }


@app.post("/admin/modify")
async def admin_modify(
    data: dict,
    request: Request,
    session: Session = Depends(get_session),
):
    validate_admin_session(request, session, 'Admin')

    user_statement = select(User).where(User.zid == data.get('zid'))
    target_user = session.exec(user_statement).first()
    if not target_user:
        return {"status": "error", "message": "User account not found"}
    
    if data.get('total_signature') is not None: 
        target_user.total_signature = data['total_signature']

    if data.get('current_signature') is not None: 
        target_user.current_signature = data['current_signature']

    session.add(target_user)
    session.commit()

    return {
        "status": "success",
    }
    

@app.post("/admin/redeem/{qr_code}")
async def admin_redeemscan_qrcode(
    qr_code: str, 
    request: Request, 
    session: Session = Depends(get_session),
):
    # authorizing
    validate_admin_session(request, session)

    #redeem
    if len(qr_code) < 16:
        return {"status": "error", "message": "Invalid QR code format"}
    
    signature_token = qr_code[-8:]
    statement = select(CheckIn).where(CheckIn.signature_token == signature_token)
    row = session.exec(statement).first()
    if not row:
        return {"status": "error", "message": "unautho request"}


    zid = qr_code[:8]
    user_statement = select(User).where(User.zid == zid)
    target_user = session.exec(user_statement).first()
    if not target_user:
        return {"status": "error", "message": "User account not found"}
    
    if target_user.current_signature < 20:
        return {"status": "error", "message": f"Not enough stamps, {target_user.name} now has {target_user.current_signature} signatures"}
    
    target_user.current_signature -= 20
    target_user.hoodies_collected += 1
    session.add(target_user)
    session.commit()

    return {
        "status": "success",
        "message": f"Successfully redeemed! {target_user.name} now has {target_user.current_signature} signatures."
    }


@app.post("/admin/scan/{qr_code}")
async def scan_qrcode(
    qr_code: str, 
    request: Request, 
    session: Session = Depends(get_session),
    # Require an admin password to be sent in the request headers
    # x_admin_token: str = Header(None) 
):
    # authorizing
    admin_session_id = request.cookies.get("admin_session_id")
    if not admin_session_id:
        print("401 no admin token")
        raise HTTPException(status_code=401, detail="Unauthorized: Admin access required")
    
    leader_statement = select(Admin).where(Admin.session_id == admin_session_id)
    leader = session.exec(leader_statement).first()

    if not leader:
        print("401 Admin access invalid")
        raise HTTPException(status_code=401, detail="Unauthorized: Admin access invalid")
    
    curr_time = get_current_time()
    
    if curr_time > leader.expires_at:
        print("401 Session expired")
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")

    #qrcode checking
    if len(qr_code) < 16:
        return {"status": "error", "message": "Invalid QR code format"}
    
    signature_token = qr_code[-8:]
    statement = select(CheckIn).where(CheckIn.signature_token == signature_token)
    row = session.exec(statement).first()
    if not row:
        return {"status": "error", "message": "No check-in found for today"}
    
    if row.signed:
        return {"status": "error", "message": "Already checked in for today"}

    row.signed = True
    session.add(row)


    zid = qr_code[:8]
    user_statement = select(User).where(User.zid == zid)
    target_user = session.exec(user_statement).first()
    if not target_user:
        return {"status": "error", "message": "User account not found"}
    
    target_user.total_signature += 1
    target_user.current_signature += 1
    session.add(target_user)

    session.commit()

    return {
        "status": "success",
        "message": f"Successfully stamped! {target_user.name} now has {target_user.current_signature} signatures."
    }