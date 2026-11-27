import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AppShell } from './AppShell'
import { LivePage } from '../pages/Live'
import { HistoryPage } from '../pages/History'
import { SessionDetailPage } from '../pages/SessionDetail'
import { LabPage } from '../pages/Lab'
import { SystemPage } from '../pages/System'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/live" replace />} />
          <Route path="/live" element={<LivePage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/history/:id" element={<SessionDetailPage />} />
          <Route path="/lab" element={<LabPage />} />
          <Route path="/system" element={<SystemPage />} />
          <Route path="*" element={<Navigate to="/live" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
