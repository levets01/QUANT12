import { useEffect, useRef, useState } from 'react'
import * as d3 from 'd3'
import type { AgentInfo, AgentState, QuantEvent } from '../types'

const STATE_COLORS: Record<AgentState, string> = {
  waiting: '#94a3b8', analyzing: '#3b82f6', completed: '#10b981',
  blocked: '#f97316', disconnected: '#64748b', error: '#ef4444',
}
const STATE_LABELS: Record<AgentState, string> = {
  waiting: 'Esperando', analyzing: 'Analizando', completed: 'Completado',
  blocked: 'Bloqueado', disconnected: 'Desconectado', error: 'Error',
}

interface Props { agents: AgentInfo[]; events: QuantEvent[]; selectedId: string | null; onSelect: (id: string | null) => void }

export function AgentNetwork({ agents, events, selectedId, onSelect }: Props) {
  const svgRef = useRef<SVGSVGElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ w: 600, h: 520 })
  const particleQueue = useRef<QuantEvent[]>([])
  const animating = useRef(false)

  useEffect(() => {
    const el = wrapRef.current; if (!el) return
    const ro = new ResizeObserver(() => { const r = el.getBoundingClientRect(); setSize({ w: Math.max(320, r.width), h: Math.max(380, r.height) }) })
    ro.observe(el); const r = el.getBoundingClientRect(); setSize({ w: Math.max(320, r.width), h: Math.max(380, r.height) })
    return () => ro.disconnect()
  }, [])

  // feed real events into particle queue
  const lastLen = useRef(0)
  useEffect(() => {
    if (events.length <= lastLen.current) { lastLen.current = events.length; return }
    const fresh = events.slice(lastLen.current)
    lastLen.current = events.length
    for (const ev of fresh) if (ev.agent && ev.agent !== 'CORE') particleQueue.current.push(ev)
    pumpParticles()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [events])

  function pumpParticles() {
    if (animating.current) return
    const ev = particleQueue.current.shift(); if (!ev) return
    animating.current = true
    const svg = d3.select(svgRef.current)
    const w = size.w, h = size.h, cx = w / 2, cy = h / 2
    const radius = Math.min(w, h) / 2 - 70
    const idx = agents.findIndex(a => a.id === ev.agent)
    if (idx < 0) { animating.current = false; pumpParticles(); return }
    const angle = (idx / Math.max(agents.length, 1)) * 2 * Math.PI - Math.PI / 2
    const nx = cx + radius * Math.cos(angle), ny = cy + radius * Math.sin(angle)
    // illuminate connection
    svg.select(`#link-${ev.agent}`).classed('active', true).classed('flow', true)
    const particle = svg.append('circle').attr('class', 'particle').attr('r', 3).attr('cx', nx).attr('cy', ny).attr('opacity', 0.9)
    particle.transition().duration(650).attr('cx', cx).attr('cy', cy).attr('opacity', 0.2).remove()
      .on('end', () => {
        svg.select(`#link-${ev.agent}`).classed('active', false).classed('flow', false)
        animating.current = false; pumpParticles()
      })
  }

  // render network
  useEffect(() => {
    const svg = d3.select(svgRef.current); svg.selectAll('*').remove()
    const w = size.w, h = size.h, cx = w / 2, cy = h / 2
    const radius = Math.min(w, h) / 2 - 70
    const n = Math.max(agents.length, 1)

    const linkG = svg.append('g')
    const nodeG = svg.append('g')

    agents.forEach((a, i) => {
      const angle = (i / n) * 2 * Math.PI - Math.PI / 2
      const nx = cx + radius * Math.cos(angle), ny = cy + radius * Math.sin(angle)
      linkG.append('line').attr('id', `link-${a.id}`).attr('class', 'agent-link')
        .attr('x1', cx).attr('y1', cy).attr('x2', nx).attr('y2', ny)
    })

    // center QUANT CORE
    nodeG.append('circle').attr('cx', cx).attr('cy', cy).attr('r', 34).attr('fill', '#0f172a')
    nodeG.append('circle').attr('cx', cx).attr('cy', cy).attr('r', 38).attr('fill', 'none').attr('stroke', '#6366f1').attr('stroke-width', 1.5).attr('opacity', 0.5)
    nodeG.append('text').attr('x', cx).attr('y', cy - 2).attr('text-anchor', 'middle').attr('fill', '#fff').attr('font-size', 9).attr('font-weight', 700).text('QUANT')
    nodeG.append('text').attr('x', cx).attr('y', cy + 9).attr('text-anchor', 'middle').attr('fill', '#a5b4fc').attr('font-size', 9).attr('font-weight', 700).text('CORE')

    agents.forEach((a, i) => {
      const angle = (i / n) * 2 * Math.PI - Math.PI / 2
      const nx = cx + radius * Math.cos(angle), ny = cy + radius * Math.sin(angle)
      const color = STATE_COLORS[a.state] || STATE_COLORS.waiting
      const g = nodeG.append('g').attr('class', 'agent-node').style('cursor', 'pointer')
        .on('click', () => onSelect(selectedId === a.id ? null : a.id))
      const analyzing = a.state === 'analyzing'
      if (analyzing) g.append('circle').attr('class', 'pulse').attr('cx', nx).attr('cy', ny).attr('fill', color)
      g.append('circle').attr('cx', nx).attr('cy', ny).attr('r', selectedId === a.id ? 17 : 14)
        .attr('fill', '#fff').attr('stroke', color).attr('stroke-width', selectedId === a.id ? 3 : 2)
      g.append('circle').attr('cx', nx).attr('cy', ny).attr('r', 6).attr('fill', color)
      g.append('text').attr('x', nx).attr('y', ny + 28).attr('text-anchor', 'middle').attr('font-size', 9).attr('font-weight', 600).attr('fill', '#334155').text(a.id)
      g.append('text').attr('x', nx).attr('y', ny + 38).attr('text-anchor', 'middle').attr('font-size', 7.5).attr('fill', '#64748b').text(shortName(a.name))
      g.append('title').text(`${a.id} ${a.name} — ${STATE_LABELS[a.state]}: ${a.state_detail}`)
    })
  }, [agents, size, selectedId, onSelect])

  return (
    <div className="card p-3 h-full flex flex-col">
      <div className="flex items-center justify-between mb-1 px-1">
        <h2 className="text-sm font-semibold">Red de agentes</h2>
        <div className="flex flex-wrap gap-1.5 text-[9px]">
          {(Object.keys(STATE_LABELS) as AgentState[]).map(s => (
            <span key={s} className="flex items-center gap-1"><span className="w-2 h-2 rounded-full" style={{ background: STATE_COLORS[s] }} />{STATE_LABELS[s]}</span>
          ))}
        </div>
      </div>
      <div ref={wrapRef} className="flex-1 min-h-[380px] relative">
        <svg ref={svgRef} width={size.w} height={size.h} className="w-full h-full" />
      </div>
    </div>
  )
}

function shortName(name: string) { return name.length > 14 ? name.slice(0, 13) + '…' : name }

export { STATE_COLORS, STATE_LABELS }
