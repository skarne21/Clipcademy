// Routes and layout for the React app (US-77). Hash routing, so any static host serves it with no rewrites.
import { HashRouter, MemoryRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, RequireUser, homeFor, useAuth } from './auth.jsx'
import { Spinner, ToastProvider } from './components/ui.jsx'
import { Layout } from './components/Layout.jsx'
import { Landing } from './pages/Landing.jsx'
import { NotFound } from './pages/NotFound.jsx'
import { SignIn } from './pages/auth/SignIn.jsx'
import { SignUp } from './pages/auth/SignUp.jsx'
import { CheckEmail } from './pages/auth/CheckEmail.jsx'
import { Verify } from './pages/auth/Verify.jsx'
import { ForgotPassword, ResetPassword } from './pages/auth/Password.jsx'
import { Privacy } from './pages/auth/Privacy.jsx'
import { Account } from './pages/auth/Account.jsx'
import { CompleteProfile } from './pages/auth/CompleteProfile.jsx'
import { TeacherDashboard } from './pages/teacher/Dashboard.jsx'
import { TeacherClass } from './pages/teacher/ClassPage.jsx'
import { UnitPage } from './pages/teacher/UnitPage.jsx'
import { StudentDashboard } from './pages/student/Dashboard.jsx'
import { StudentClass } from './pages/student/ClassPage.jsx'
import { JoinPage } from './pages/student/JoinPage.jsx'
import { Player } from './pages/student/Player.jsx'
import { StudySetPage } from './pages/student/StudySetPage.jsx'
import { Feedback } from './pages/Feedback.jsx'
import { Premium } from './pages/Premium.jsx'
import { Admin } from './pages/Admin.jsx'
import { TourHost, TourPage } from './walkthrough/Tour.jsx'

function Home() {
  const { user } = useAuth()
  if (user === undefined) return <div className="container page"><Spinner /></div>
  return user ? <Navigate to={homeFor(user)} replace /> : <Landing />
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="signin" element={<SignIn />} />
        <Route path="signup" element={<SignUp />} />
        <Route path="check-email" element={<CheckEmail />} />
        <Route path="verify" element={<Verify />} />
        <Route path="forgot" element={<ForgotPassword />} />
        <Route path="reset" element={<ResetPassword />} />
        <Route path="privacy" element={<Privacy />} />
        <Route path="feedback" element={<Feedback />} />
        <Route path="premium" element={<Premium />} />
        <Route path="tour/:which" element={<TourPage />} />
        <Route path="account" element={<RequireUser><Account /></RequireUser>} />
        <Route path="complete-profile" element={<RequireUser allowIncomplete><CompleteProfile /></RequireUser>} />
        <Route path="admin" element={<RequireUser><Admin /></RequireUser>} />
        <Route path="teacher" element={<RequireUser role="teacher"><TeacherDashboard /></RequireUser>} />
        <Route path="teacher/classes/:classId" element={<RequireUser role="teacher"><TeacherClass /></RequireUser>} />
        <Route path="teacher/units/:unitId" element={<RequireUser role="teacher"><UnitPage /></RequireUser>} />
        <Route path="student" element={<RequireUser role="student"><StudentDashboard /></RequireUser>} />
        <Route path="student/study-sets/:setId" element={<RequireUser role="student"><StudySetPage /></RequireUser>} />
        <Route path="student/classes/:classId" element={<RequireUser role="student"><StudentClass /></RequireUser>} />
        <Route path="student/units/:unitId" element={<RequireUser role="student"><Player /></RequireUser>} />
        <Route path="join/:code" element={<JoinPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

export function App({ api, router = 'hash', initialEntries = ['/'] }) {
  const Router = router === 'memory' ? MemoryRouter : HashRouter
  const routerProps = router === 'memory' ? { initialEntries } : {}
  return (
    <Router {...routerProps}>
      <AuthProvider api={api}>
        <ToastProvider>
          <AppRoutes />
          <TourHost />
        </ToastProvider>
      </AuthProvider>
    </Router>
  )
}
