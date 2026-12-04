import { useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { clearAuthSession, getStoredToken, getStoredUser } from './api/client';
import { AppShell } from './components/AppShell';
import { AddMemberPage } from './pages/AddMemberPage';
import { BulkImportPage } from './pages/BulkImportPage';
import { DashboardPage } from './pages/DashboardPage';
import { LoginPage } from './pages/LoginPage';
import { MemberDetailPage } from './pages/MemberDetailPage';
import { MembersListPage } from './pages/MembersListPage';
import { RemindersPage } from './pages/RemindersPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import type { User } from './types';

export function App() {
  const [user, setUser] = useState<User | null>(() =>
    getStoredToken() ? getStoredUser() : null
  );
  const [pendingReminders, setPendingReminders] = useState(0);

  function handleLogout() {
    clearAuthSession();
    setUser(null);
  }

  if (!user) {
    return (
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage onSuccess={setUser} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    );
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={
            <AppShell
              user={user}
              pendingReminders={pendingReminders}
              onLogout={handleLogout}
              showFab
            >
              <DashboardPage user={user} onPendingChange={setPendingReminders} />
            </AppShell>
          }
        />
        <Route
          path="/members"
          element={
            <AppShell
              user={user}
              pendingReminders={pendingReminders}
              onLogout={handleLogout}
              showFab
            >
              <MembersListPage />
            </AppShell>
          }
        />
        <Route
          path="/members/new"
          element={
            <AppShell user={user} onLogout={handleLogout} hideChrome>
              <AddMemberPage />
            </AppShell>
          }
        />
        <Route
          path="/members/:id"
          element={
            <AppShell user={user} pendingReminders={pendingReminders} onLogout={handleLogout}>
              <MemberDetailPage user={user} />
            </AppShell>
          }
        />
        <Route
          path="/reminders"
          element={
            <AppShell user={user} pendingReminders={pendingReminders} onLogout={handleLogout}>
              <RemindersPage user={user} onPendingChange={setPendingReminders} />
            </AppShell>
          }
        />
        <Route
          path="/reports"
          element={
            user.role === 'OWNER' ? (
              <AppShell user={user} pendingReminders={pendingReminders} onLogout={handleLogout}>
                <ReportsPage />
              </AppShell>
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route
          path="/settings"
          element={
            user.role === 'OWNER' ? (
              <AppShell user={user} pendingReminders={pendingReminders} onLogout={handleLogout}>
                <SettingsPage />
              </AppShell>
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route
          path="/import"
          element={
            <AppShell user={user} pendingReminders={pendingReminders} onLogout={handleLogout}>
              <BulkImportPage />
            </AppShell>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
