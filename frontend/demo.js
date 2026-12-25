// Loaded only in the static Pages build. Each browser owns a separate SQLite snapshot.
window.demoRequest = (() => {
  const boot = document.getElementById('boot')
  boot.showModal()
  const db = '/tmp/demo.db'
  const key = 'dellivery-ndr:review:v1'
  const initialize = async () => {
    const loader = document.createElement('script')
    loader.src = './runtime/pyodide.js'
    await new Promise((resolve, reject) => {
      loader.onload = resolve
      loader.onerror = reject
      document.head.append(loader)
    })
    const [py, response] = await Promise.all([
      loadPyodide({indexURL: new URL('./runtime/', location.href).href}),
      fetch('./engine.json')
    ])
    await py.loadPackage(['sqlite3', 'hashlib'])
    const files = await response.json()
    for (const folder of ['rescue', 'config']) py.FS.mkdirTree(py.FS.cwd()+'/'+folder)
    for (const [name, content] of Object.entries(files)) {
      if (name.startsWith('rescue/') || name.startsWith('config/')) py.FS.writeFile(py.FS.cwd()+'/'+name, content)
    }
    py.runPython(files['tools/browser_demo.py'])
    return {py, exchange: py.globals.get('exchange')}
  }
  const ready = initialize()
  let loaded = null
  return async (path, data) => {
    try {
      const {py, exchange} = await ready
      return await navigator.locks.request(key, () => {
        const snapshot = localStorage.getItem(key)
        if (snapshot && snapshot !== loaded) {
          py.FS.writeFile(db, Uint8Array.from(atob(snapshot), c => c.charCodeAt(0)))
        }
        if (!snapshot && loaded) py.FS.unlink(db)
        const [status, body] = JSON.parse(exchange(path, data ? JSON.stringify(data) : '', !snapshot))
        const bytes = py.FS.readFile(db)
        let binary = ''
        for (let i=0; i<bytes.length; i+=16384) binary += String.fromCharCode(...bytes.subarray(i,i+16384))
        const current = btoa(binary)
        if (current !== snapshot) localStorage.setItem(key, current)
        loaded = current
        boot.close()
        return {status, body}
      })
    } catch (err) {
      console.error('Unable to initialize local demo')
      document.getElementById('progress').textContent = 'Unable to start the demo. Allow site storage and refresh in a recent browser.'
      throw Error('Browser demo unavailable')
    }
  }
})()