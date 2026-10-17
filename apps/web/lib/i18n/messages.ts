/**
 * Translation catalog. Keys are flat, dotted strings; `{placeholder}` tokens are
 * interpolated at render time. English is the only shipped locale — when another
 * locale returns, add its catalog here and the provider shape already supports it.
 */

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

export const messages: Record<string, Partial<Record<MessageKey, string>>> = { en };
