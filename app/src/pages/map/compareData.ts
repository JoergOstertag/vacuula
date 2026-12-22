import { useEffect, useState } from 'react'
import { Http } from '../../http'
import { decodeRLE } from '../../components/map/utils'
import type { Neato } from '../../types'
import type { Floorplan } from '../../types/neato/gen4'

// Data side of the floor plan comparison (MapCompare.tsx draws it).

export type AnyMap = Neato.Gen3.PersistentMap | Floorplan

export interface Grid { cells: number[], width: number, height: number }

export const COMPARE_COLORS = { a: '#4f7cff', b: '#ff9f1c' } as const

// the drawer covers the lower part of the page; the plans are fitted into the rest
export const COMPARE_DRAWER_PERCENT = 45

// as in drawMap: 1 = free floor, 0 = unknown, any other value = wall
export const CELL_FREE = 1

const NO_BASE = 2147483647

/** Charge base position as 0..1 of the map picture, or null if unknown.
 *  Gen3 list entries carry it normalised already; Gen4 in mm in the map
 *  frame (same calculation as the map page). */
export function dockNormalised(map: AnyMap | undefined): [number, number] | null {
    const base = (map as { base?: unknown } | undefined)?.base
    if (!map || !Array.isArray(base)) return null
    if ('origin' in map) {
        if (base[0] === NO_BASE || base[1] === NO_BASE) return null
        const [originX, originY] = map.origin
        const [imgW, imgH] = map.imgsize
        return [((base[0] - originX) / map.resolution) / imgW, ((base[1] - originY) / map.resolution) / imgH]
    }
    return [Number(base[0]), Number(base[1])]
}

/** Number of free (explored, drivable) cells: a rough measure of how much
 *  of the floor a plan covers. */
export function freeCells(grid: Grid | undefined): number {
    return grid ? grid.cells.reduce((n, c) => n + (c === CELL_FREE ? 1 : 0), 0) : 0
}

/** Grid of one map; undefined while it loads, on error or without a map id. */
export function useGrid(serial: string, mapId: string | undefined): Grid | undefined {
    const [loaded, setLoaded] = useState<{ mapId: string, grid: Grid }>()
    useEffect(() => {
        if (!mapId) return
        let cancelled = false
        Http.getPersistentMap(serial, mapId).then(res => {
            if (cancelled) return
            const d = res.data as { rle: [number, number][], width: number, height: number }
            setLoaded({ mapId, grid: { cells: decodeRLE(d.rle), width: d.width, height: d.height } })
        }).catch(() => { /* stays "not loaded" */ })
        return () => { cancelled = true }
    }, [serial, mapId])
    return loaded && loaded.mapId === mapId ? loaded.grid : undefined
}
