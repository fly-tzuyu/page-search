import { afterEach, describe, expect, it, vi } from 'vitest'
import { imageUrl, searchImage } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('frontend API client', () => {
  it('posts an uploaded image to the existing search endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ candidates: [{ byme_code: 'B1' }] }), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const results = await searchImage(new File(['jpeg'], 'page.jpg', { type: 'image/jpeg' }), 4)
    expect(fetchMock).toHaveBeenCalledOnce()
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/v1\/pages\/search$/)
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe('POST')
    expect(results[0].byme_code).toBe('B1')
  })

  it('encodes a stored image path for the preview endpoint', () => {
    const path = 'C:\\storage\\page 1.jpg'
    expect(imageUrl(path)).toContain(`image_path=${encodeURIComponent(path)}`)
  })

  it('reports backend errors to the caller', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'offline' }), { status: 503 })))
    await expect(searchImage(new File(['jpeg'], 'page.jpg', { type: 'image/jpeg' }))).rejects.toThrow('offline')
  })
})
