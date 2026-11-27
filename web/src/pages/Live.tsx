import { useState } from 'react'
import { useLiveSocket } from '../hooks/useLiveSocket'
import { useTelemetry } from '../hooks/useTelemetry'
import { CameraViewport } from '../components/CameraViewport'
import { SessionToolbar } from '../components/SessionToolbar'
import { VerdictPanel } from '../components/VerdictPanel'
import { DetectionRegister } from '../components/DetectionRegister'
import { QualityPanel } from '../components/QualityPanel'
import { ComputeBudget } from '../components/ComputeBudget'
import { EventTimeline } from '../components/EventTimeline'
import { TelemetryStrip } from '../components/TelemetryStrip'
import { TopBar } from '../components/TopBar'

export function LivePage() {
  const { liveState, socketStatus } = useLiveSocket()
  const telemetry = useTelemetry()
  const [showAnnotated, setShowAnnotated] = useState(false)

  return (
    <>
      <TopBar liveState={liveState} socketStatus={socketStatus} pageTitle="Live Inspection" />

      <SessionToolbar
        liveState={liveState}
        showAnnotated={showAnnotated}
        onToggleAnnotated={() => setShowAnnotated(a => !a)}
      />

      <div className="cockpit-body">
        {/* Main camera column */}
        <div className="viewport-column">
          <CameraViewport liveState={liveState} showAnnotated={showAnnotated} />
        </div>

        {/* Right inspector panel */}
        <aside className="inspector-panel">
          <div className="inspector-scroll">
            <VerdictPanel liveState={liveState} />
            <DetectionRegister detections={liveState?.detections ?? []} />
            <QualityPanel quality={liveState?.quality ?? null} />
            <ComputeBudget telemetry={telemetry} />
            <EventTimeline liveState={liveState} />
          </div>
        </aside>
      </div>

      <TelemetryStrip telemetry={telemetry} liveState={liveState} />
    </>
  )
}
