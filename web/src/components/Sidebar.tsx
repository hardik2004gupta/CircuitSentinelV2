import { NavLink } from 'react-router-dom'
import { Camera, FlaskConical, Terminal, LayoutGrid } from 'lucide-react'

const NAV_ITEMS = [
  { to: '/live',    icon: Camera,       label: 'Live'    },
  { to: '/history', icon: LayoutGrid,   label: 'History' },
  { to: '/lab',     icon: FlaskConical, label: 'Lab'     },
  { to: '/system',  icon: Terminal,     label: 'System'  },
]

export function Sidebar() {
  return (
    <nav className="nav-rail">
      <div className="nav-logo">
        <div className="nav-logo-mark">CS</div>
      </div>

      {NAV_ITEMS.map(({ to, icon: Icon, label }) => (
        <NavLink
          key={to}
          to={to}
          className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
          title={label}
        >
          <Icon size={18} strokeWidth={1.8} />
          <span className="nav-item-label">{label}</span>
        </NavLink>
      ))}

      <div className="nav-spacer" />
    </nav>
  )
}
