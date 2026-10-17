/**
 * Translation catalogs. Keys are flat, dotted strings; `{placeholder}` tokens are
 * interpolated at render time. English doubles as the fallback dictionary, so a
 * key present here is also the string shown when another locale omits it.
 */

import type { Locale } from "./config";

const en = {
  // Shared
  "common.language": "Language",

  // Auth — shared brand panel
  "auth.headline": "English mastery, guided by an AI that adapts to you.",
  "auth.subhead":
    "ASSET pairs an autonomous tutor with a complete classroom toolkit, so learners practise what they actually need next.",
  "auth.feature1": "A tutor that remembers every learner's progress",
  "auth.feature2": "Lessons, quizzes and games generated on demand",
  "auth.feature3": "Real-time mastery analytics for every classroom",

  // Auth — login
  "login.title": "Welcome Back",
  "login.subtitle": "Log in to your ASSET AI account",
  "login.email": "Email Address",
  "login.password": "Password",
  "login.submit": "Log In",
  "login.submitting": "Logging In...",
  "login.noAccount": "Don't have an account?",
  "login.signupLink": "Sign up",
  "login.errorFallback": "Unable to reach the API. Make sure the FastAPI server is running.",

  // Auth — signup
  "signup.title": "Create Account",
  "signup.subtitle": "Join ASSET AI to start your personalized journey",
  "signup.name": "Full Name",
  "signup.email": "Email Address",
  "signup.password": "Password",
  "signup.role": "Role",
  "signup.level": "Proficiency Level",
  "signup.submit": "Sign Up",
  "signup.submitting": "Creating Account...",
  "signup.haveAccount": "Already have an account?",
  "signup.loginLink": "Log in",
  "signup.passwordTooShort": "Password must be at least 8 characters.",
  "signup.errorFallback": "Unable to reach the API. Make sure the FastAPI server is running.",
  "signup.roleLearnerDesc": "I want to learn English",
  "signup.roleTeacherDesc": "I want to teach and create lessons",
  "signup.levelHint": "You can change this any time from your profile.",
  "role.learner": "Learner",
  "role.teacher": "Teacher",

  // Dashboard — navigation & chrome
  "nav.hub": "Learning Hub",
  "nav.library": "Content Library & Quality",
  "nav.companion": "AI Companion",
  "nav.progress": "Progress & Analytics",
  "nav.profile": "Learner Profile & Goals",
  "nav.settings": "Settings",
  "dash.classroom": "Classroom Control",
  "dash.loggedInAs": "Logged in as",
  "dash.logout": "Log out",
  "dash.welcome": "Welcome back, {name}! 🚀",
  "dash.welcomePlain": "Welcome back, Learner! 🚀",
  "dash.agentActive": "Autonomous Pedagogical Agent Active",
  "dash.closeSidebar": "Close sidebar",
  "dash.openSidebar": "Open sidebar",
  "dash.streak": "Streak",
  "dash.accuracy": "Accuracy",
  "dash.learnerSpace": "Learner space",
  "dash.teacherSpace": "Teaching space",
  "dash.teachingAssistant": "Teaching assistant",
  "auth.logout": "Log out",
  "nav.primary": "Primary",
  "nav.workspace": "Workspace",
  "nav.teaching": "Teaching",
  "nav.account": "Account",
  "nav.studio": "Agent Studio",
  "nav.classroom": "Classroom",
  "nav.admin": "Admin console",
  "nav.legal": "Policies",

  // Classroom
  "classroom.title": "Classroom Control",
  "classroom.backToDashboard": "Back to Dashboard",
  "classroom.createStudio": "Create in Studio",
} as const;

export type MessageKey = keyof typeof en;

const fa: Partial<Record<MessageKey, string>> = {
  "common.language": "زبان",

  "auth.headline": "تسلط بر انگلیسی، با هدایت هوش مصنوعی‌ای که با شما هماهنگ می‌شود.",
  "auth.subhead":
    "ASSET یک مربی خودمختار را با جعبه‌ابزار کامل کلاس درس ترکیب می‌کند تا زبان‌آموزان همان چیزی را تمرین کنند که واقعاً به آن نیاز دارند.",
  "auth.feature1": "مربی‌ای که پیشرفت هر زبان‌آموز را به خاطر می‌سپارد",
  "auth.feature2": "درس، آزمون و بازی به‌صورت درخواستی ساخته می‌شود",
  "auth.feature3": "تحلیل بلادرنگ تسلط برای هر کلاس",

  "login.title": "خوش آمدید",
  "login.subtitle": "به حساب ASSET AI خود وارد شوید",
  "login.email": "ایمیل",
  "login.password": "گذرواژه",
  "login.submit": "ورود",
  "login.submitting": "در حال ورود...",
  "login.noAccount": "حساب کاربری ندارید؟",
  "login.signupLink": "ثبت‌نام",
  "login.errorFallback": "اتصال به API برقرار نشد. مطمئن شوید سرور FastAPI در حال اجراست.",

  "signup.title": "ایجاد حساب",
  "signup.subtitle": "برای شروع مسیر یادگیری شخصی‌سازی‌شده به ASSET AI بپیوندید",
  "signup.name": "نام و نام خانوادگی",
  "signup.email": "ایمیل",
  "signup.password": "گذرواژه",
  "signup.role": "نقش",
  "signup.level": "سطح مهارت",
  "signup.submit": "ثبت‌نام",
  "signup.submitting": "در حال ایجاد حساب...",
  "signup.haveAccount": "از قبل حساب دارید؟",
  "signup.loginLink": "ورود",
  "signup.passwordTooShort": "گذرواژه باید حداقل ۸ کاراکتر باشد.",
  "signup.errorFallback": "اتصال به API برقرار نشد. مطمئن شوید سرور FastAPI در حال اجراست.",
  "signup.roleLearnerDesc": "می‌خواهم انگلیسی یاد بگیرم",
  "signup.roleTeacherDesc": "می‌خواهم تدریس کنم و درس بسازم",
  "signup.levelHint": "هر زمان می‌توانید آن را از پروفایل خود تغییر دهید.",
  "role.learner": "زبان‌آموز",
  "role.teacher": "معلم",

  "nav.hub": "مرکز یادگیری",
  "nav.library": "کتابخانه محتوا و کیفیت",
  "nav.companion": "همراه هوش مصنوعی",
  "nav.progress": "پیشرفت و تحلیل",
  "nav.profile": "پروفایل و اهداف زبان‌آموز",
  "nav.settings": "تنظیمات",
  "dash.classroom": "مدیریت کلاس",
  "dash.loggedInAs": "واردشده به عنوان",
  "dash.logout": "خروج",
  "dash.welcome": "خوش آمدی، {name}! 🚀",
  "dash.welcomePlain": "خوش برگشتی، زبان‌آموز!",
  "dash.agentActive": "عامل آموزشی خودمختار فعال است",
  "dash.closeSidebar": "بستن نوار کناری",
  "dash.openSidebar": "باز کردن نوار کناری",
  "dash.streak": "زنجیره",
  "dash.accuracy": "دقت",
  "dash.learnerSpace": "فضای زبان‌آموز",
  "dash.teacherSpace": "فضای آموزش",
  "dash.teachingAssistant": "دستیار آموزش",
  "auth.logout": "خروج",
  "nav.primary": "ناوبری اصلی",
  "nav.workspace": "فضای کار",
  "nav.teaching": "آموزش",
  "nav.account": "حساب",
  "nav.studio": "استودیو ایجنت",
  "nav.classroom": "کلاس درس",
  "nav.admin": "کنسول مدیریت",
  "nav.legal": "سیاست‌ها",

  "classroom.title": "مدیریت کلاس",
  "classroom.backToDashboard": "بازگشت به داشبورد",
  "classroom.createStudio": "ساخت در استودیو",
};

export const messages: Record<Locale, Partial<Record<MessageKey, string>>> = { en, fa };
