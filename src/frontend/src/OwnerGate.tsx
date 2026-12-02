import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { useEffect, useRef, useState } from 'react';
import App from './App';
import { packagedDesktop } from './api/nativeTransport';

const LOCK = 'lighthouse-owner-locked';
type Status = 'locked' | 'authenticated';
const readStatus = () => invoke<Status>('owner_status');

export default function OwnerGate() {
  const supported = packagedDesktop();
  const [unlocked, setUnlocked] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const generation = useRef(0);
  const lastActivity = useRef(0);

  useEffect(() => {
    if (!supported) return;
    let stopped = false;
    let unlisten: (() => void) | undefined;
    function lock() {
      generation.current += 1;
      lastActivity.current = 0;
      setUnlocked(false);
    }
    window.addEventListener(LOCK, lock);
    void listen(LOCK, lock).then(cleanup => {
      if (stopped) cleanup();
      else unlisten = cleanup;
    }).catch(() => { if (!stopped) lock(); });
    return () => {
      stopped = true;
      unlisten?.();
      window.removeEventListener(LOCK, lock);
    };
  }, [supported]);

  useEffect(() => {
    if (!unlocked) return;
    let disposed = false;
    let checking = false;
    const refresh = async (activity: boolean) => {
      if (checking) return;
      checking = true;
      try {
        const status = await (activity ? invoke<Status>('owner_activity') : readStatus());
        if (!disposed && status !== 'authenticated') window.dispatchEvent(new Event(LOCK));
      } catch {
        if (!disposed) window.dispatchEvent(new Event(LOCK));
      } finally {
        checking = false;
      }
    };
    function activity(event: Event) {
      const now = performance.now();
      if (!event.isTrusted || document.visibilityState !== 'visible' || now - lastActivity.current < 60_000) return;
      lastActivity.current = now;
      void refresh(true);
    }
    window.addEventListener('pointerdown', activity);
    window.addEventListener('keydown', activity);
    const polling = window.setInterval(() => void refresh(false), 30_000);
    return () => {
      disposed = true;
      window.clearInterval(polling);
      window.removeEventListener('pointerdown', activity);
      window.removeEventListener('keydown', activity);
    };
  }, [unlocked]);

  async function login() {
    const current = generation.current;
    setMessage('');
    setPending(true);
    try {
      if (await invoke<Status>('owner_login') === 'authenticated' && current === generation.current) {
        lastActivity.current = performance.now();
        setUnlocked(true);
      }
    } catch (error) {
      if (current === generation.current) {
        setMessage(error === 'cancelled' ? 'Windows Hello sign-in was not completed.' : 'Cannot sign in. Check Lighthouse setup or recovery status.');
      }
    } finally {
      setPending(false);
    }
  }

  async function logout() {
    window.dispatchEvent(new Event(LOCK));
    setMessage('');
    setPending(true);
    try {
      if (!await invoke<boolean>('owner_logout')) setMessage('Lighthouse is locked. The backend could not confirm session revocation.');
    } catch {
      setMessage('Lighthouse is locked. The backend could not confirm session revocation.');
    } finally {
      setPending(false);
    }
  }

  if (unlocked) return <>
    <button type="button" className="owner-logout" onClick={() => void logout()}>Sign out</button>
    <App />
  </>;
  return <main className="owner-gate">
    <h1>Lighthouse is locked</h1>
    <p>{supported ? 'Sign in as the Owner with Windows Hello.' : 'Open the packaged Windows app to sign in.'}</p>
    {supported && <button type="button" disabled={pending} onClick={() => void login()}>{pending ? 'Please wait…' : 'Sign in with Windows Hello'}</button>}
    {message && <p role="status">{message}</p>}
  </main>;
}
