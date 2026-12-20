import * as leaflet from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'
import { t } from '../../shared/i18n'

export type MapPin = { id: string; name: string; latitude: number; longitude: number }

const tileUrl = import.meta.env.VITE_OYNA_MAP_TILES ?? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
const osmCredit = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
const markerIcon = leaflet.divIcon({ className: 'venue-map-pin', iconSize: [28, 28], iconAnchor: [14, 14] })

export function MapCanvas({ pins, selectedId, onSelect }: {
  pins: MapPin[]
  selectedId: string | null
  onSelect?: (id: string) => void
}) {
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<leaflet.Map | null>(null)
  const bounds = useRef<leaflet.LatLngBounds | null>(null)
  const markers = useRef(new Map<string, leaflet.Marker>())
  const [tilesFailed, setTilesFailed] = useState(false)
  const zoomIn = t("Zoom in")
  const zoomOut = t("Zoom out")

  useEffect(() => {
    if (!element.current) return
    const instance = leaflet.map(element.current, { zoomControl: false, scrollWheelZoom: false, minZoom: 3 })
    map.current = instance
    instance.attributionControl.setPrefix(false)
    leaflet.control.zoom({ zoomInTitle: zoomIn, zoomOutTitle: zoomOut }).addTo(instance)
    const tiles = leaflet.tileLayer(tileUrl, {
      attribution: osmCredit,
      maxZoom: 19,
      keepBuffer: 1,
      referrerPolicy: 'strict-origin-when-cross-origin',
    }).addTo(instance)
    let loaded = false
    tiles.on('loading', () => { loaded = false })
    tiles.on('tileload', () => { loaded = true; setTilesFailed(false) })
    tiles.on('load', () => setTilesFailed(!loaded))
    const observer = new ResizeObserver(() => instance.invalidateSize({ pan: false }))
    observer.observe(element.current)
    return () => {
      observer.disconnect()
      instance.remove()
      map.current = null
    }
  }, [zoomIn, zoomOut])

  useEffect(() => {
    const instance = map.current
    if (!instance || pins.length === 0) return
    const markerLayer = leaflet.layerGroup().addTo(instance)
    const registered = markers.current
    for (const pin of pins) {
      const marker = leaflet.marker([pin.latitude, pin.longitude], {
        icon: markerIcon,
        keyboard: Boolean(onSelect),
        interactive: Boolean(onSelect),
        title: pin.name,
        alt: pin.name,
      })
      marker.on('add', () => {
        const icon = marker.getElement()
        icon?.setAttribute('aria-label', pin.name)
        if (!onSelect) icon?.setAttribute('role', 'img')
      })
      marker.on('click', () => onSelect?.(pin.id))
      marker.addTo(markerLayer)
      registered.set(pin.id, marker)
    }
    const area = leaflet.latLngBounds(pins.map(pin => [pin.latitude, pin.longitude]))
    bounds.current = area
    instance.fitBounds(area, { padding: [28, 28], maxZoom: 16, animate: false })
    return () => {
      markerLayer.remove()
      registered.clear()
    }
  }, [pins, onSelect, zoomIn, zoomOut])

  useEffect(() => {
    for (const [id, marker] of markers.current) {
      marker.getElement()?.classList.toggle('venue-map-pin-selected', id === selectedId)
      marker.setZIndexOffset(id === selectedId ? 1000 : 0)
    }
    const selected = selectedId && markers.current.get(selectedId)
    if (selected) map.current?.panInside(selected.getLatLng(), { padding: [44, 44], animate: false })
  }, [pins, selectedId, zoomIn, zoomOut])

  return <div className="venue-map-frame">
    <div ref={element} className="venue-map-canvas" role="region" aria-label={t("Map of venues")} />
    {pins.length > 1 && <button className="button button-outline venue-map-reset" type="button" onClick={() => {
      if (bounds.current) map.current?.fitBounds(bounds.current, { padding: [28, 28], maxZoom: 16, animate: false })
    }}>{t("Show all pins")}</button>}
    {tilesFailed && <p className="venue-map-status" role="status">{t("Map tiles could not load. You can still open venue details.")}</p>}
  </div>
}
