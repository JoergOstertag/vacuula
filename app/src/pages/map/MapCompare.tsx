import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import styles from './map.module.scss'
import Input from '../../components/input/input'
import Button from '../../components/button/button'
import {
    CELL_FREE, COMPARE_COLORS, COMPARE_DRAWER_PERCENT, dockNormalised,
    type AnyMap, type Grid,
} from './compareData'

// Two floor plans drawn on top of each other, aligned at the charge base, so
// one can see which is more complete before keeping one of them. The robot
// keeps its real map itself; this only compares the pictures it uploaded.

function hexToRgb(hex: string): [number, number, number] {
    const n = parseInt(hex.slice(1), 16)
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

interface MapCompareProps {
    mapA?: AnyMap
    mapB?: AnyMap
    gridA?: Grid
    gridB?: Grid
}

export default function MapCompare({ mapA, mapB, gridA, gridB }: MapCompareProps) {
    const canvasRef = useRef<HTMLCanvasElement>(null)
    const [sizeKey, setSizeKey] = useState(0)

    useEffect(() => {
        const canvas = canvasRef.current
        if (!canvas || typeof ResizeObserver === 'undefined') return
        const observer = new ResizeObserver(() => setSizeKey(k => k + 1))
        observer.observe(canvas)
        return () => observer.disconnect()
    }, [])

    useEffect(() => {
        const canvas = canvasRef.current
        if (!canvas || !gridA || !gridB) return
        const rect = canvas.getBoundingClientRect()
        const dpr = window.devicePixelRatio || 1
        canvas.width = Math.max(1, Math.round(rect.width * dpr))
        canvas.height = Math.max(1, Math.round(rect.height * dpr))
        const ctx = canvas.getContext('2d')
        if (!ctx) return
        ctx.clearRect(0, 0, canvas.width, canvas.height)

        // shift of B (in cells) so both charge bases lie on the same spot;
        // without a known base both pictures are laid on top of each other unshifted
        const dA = dockNormalised(mapA)
        const dB = dockNormalised(mapB)
        const dx = dA && dB ? dA[0] * gridA.width - dB[0] * gridB.width : 0
        const dy = dA && dB ? dA[1] * gridA.height - dB[1] * gridB.height : 0

        const minX = Math.min(0, dx), minY = Math.min(0, dy)
        const maxX = Math.max(gridA.width, dx + gridB.width), maxY = Math.max(gridA.height, dy + gridB.height)
        const visibleH = canvas.height * (100 - COMPARE_DRAWER_PERCENT) / 100
        const scale = Math.min(canvas.width / (maxX - minX), visibleH / (maxY - minY)) * 0.95
        const ox = (canvas.width - (maxX - minX) * scale) / 2 - minX * scale
        const oy = (visibleH - (maxY - minY) * scale) / 2 - minY * scale

        const paint = (grid: Grid, color: string, shiftX: number, shiftY: number) => {
            const [r, g, b] = hexToRgb(color)
            const free = `rgba(${r},${g},${b},0.28)`
            const wall = `rgba(${r},${g},${b},0.95)`
            const size = Math.max(scale, 1)
            for (let y = 0; y < grid.height; y++) {
                for (let x = 0; x < grid.width; x++) {
                    const c = grid.cells[y * grid.width + x]
                    if (!c) continue
                    ctx.fillStyle = c === CELL_FREE ? free : wall
                    ctx.fillRect(ox + (x + shiftX) * scale, oy + (y + shiftY) * scale, size, size)
                }
            }
        }
        paint(gridA, COMPARE_COLORS.a, 0, 0)
        paint(gridB, COMPARE_COLORS.b, dx, dy)

        if (dA) {
            ctx.beginPath()
            ctx.arc(ox + dA[0] * gridA.width * scale, oy + dA[1] * gridA.height * scale, Math.max(4, scale * 2), 0, Math.PI * 2)
            ctx.fillStyle = '#ffffff'
            ctx.fill()
        }
    }, [mapA, mapB, gridA, gridB, sizeKey])

    return <canvas ref={canvasRef} className={styles.canvas} />
}

interface CompareDetailsProps {
    maps: { id: string, name: string }[]
    a?: string
    b?: string
    setA: (id: string) => void
    setB: (id: string) => void
    freeA: number
    freeB: number
    keepId?: string
    setKeepId: (id?: string) => void
    confirmKeep: () => void
    failed?: boolean
}

// Drawer part of the comparison: pick plan A and B, see how much of the floor
// each one covers, keep one (the other leaves the map list and can be brought
// back from the run history).
export function CompareDetails({ maps, a, b, setA, setB, freeA, freeB, keepId, setKeepId, confirmKeep, failed }: CompareDetailsProps) {
    const { t } = useTranslation()
    const label = (id?: string) => {
        const m = maps.find(x => x.id === id)
        if (!m) return ''
        const created = 'created_at' in m ? String((m as { created_at: string }).created_at) : m.id
        return `${m.name} (${new Date(created).toLocaleString()})`
    }
    const options = maps.map(m => ({ value: m.id, label: label(m.id) }))
    const best = Math.max(freeA, freeB, 1)
    const share = (n: number) => `${Math.round(n / best * 100)} %`
    const swatch = (color: string) => (
        <span style={{ display: 'inline-block', width: '0.8rem', height: '0.8rem', borderRadius: '0.2rem', background: color, marginRight: '0.4rem' }} />
    )
    const other = keepId === a ? b : a

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <span>{t('map.compare.explain')}</span>
            <Input type="dropdown" label={t('map.compare.planA')} options={options.filter(o => o.value !== b)} value={a ?? ''} onChange={(v) => setA(v)} />
            <Input type="dropdown" label={t('map.compare.planB')} options={options.filter(o => o.value !== a)} value={b ?? ''} onChange={(v) => setB(v)} />
            <div>
                <div>{swatch(COMPARE_COLORS.a)}{t('map.compare.planA')}: {t('map.compare.area', { share: freeA ? share(freeA) : '…' })}</div>
                <div>{swatch(COMPARE_COLORS.b)}{t('map.compare.planB')}: {t('map.compare.area', { share: freeB ? share(freeB) : '…' })}</div>
            </div>
            {!keepId ? (
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                    <Button text={t('map.compare.keepA')} style='primary' onClick={() => setKeepId(a)} />
                    <Button text={t('map.compare.keepB')} style='primary' onClick={() => setKeepId(b)} />
                </div>
            ) : (
                <>
                    <span>{t('map.compare.confirm', { keep: label(keepId), drop: label(other) })}</span>
                    {failed && <span style={{ color: 'var(--danger, #e5484d)' }}>{t('map.compare.failed')}</span>}
                    <div style={{ display: 'flex', gap: '0.5rem' }}>
                        <Button text={t('map.compare.confirmButton')} style='fail' onClick={confirmKeep} />
                        <Button text={t('map.compare.cancel')} style='secondary' onClick={() => setKeepId(undefined)} />
                    </div>
                </>
            )}
        </div>
    )
}
