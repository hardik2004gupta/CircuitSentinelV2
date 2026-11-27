import { Outlet } from 'react-router-dom'
import { Sidebar } from '../components/Sidebar'

export function AppShell() {
  return (
    <div className="cockpit-shell">
      <Sidebar />

      <div className="cockpit-main">
        <Outlet />

        <footer className="cockpit-footer">
          <div className="footer-item">
            <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--healthy)', display: 'inline-block' }} />
            Circuit Sentinal V2
          </div>
          <div className="footer-item">OpenVINO CPU — PCB Inspection</div>
          <div style={{ flex: 1 }} />
          <div className="footer-item">NO_DEFECT_OBSERVED ≠ certified defect-free</div>
        </footer>
      </div>
    </div>
  )
}
