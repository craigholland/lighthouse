import { useEffect, useRef, useState } from 'react';

export function RepoAccountForm({ cancel }: { cancel: () => void }) {
  const [label, setLabel] = useState('');
  const labelInput = useRef<HTMLInputElement>(null);
  useEffect(() => { labelInput.current?.focus(); }, []);

  return <section className="repo-account-view" aria-labelledby="add-repo-account-title">
    <p className="field-label">SETTINGS / REPO ACCOUNT</p>
    <h1 id="add-repo-account-title" className="mt-4 text-3xl font-semibold tracking-tight text-slate-100">Add Repo Account</h1>
    <p className="mt-3 text-sm text-slate-400">Connect a GitHub account or organization to Lighthouse.</p>
    <form className="detail-card mt-6" aria-labelledby="add-repo-account-title" onSubmit={event => event.preventDefault()}>
      <section className="account-form-section" aria-labelledby="provider-title">
        <h2 id="provider-title" className="field-label text-slate-400">PROVIDER</h2>
        <div className="provider-value"><span className="text-sm font-medium text-slate-200">GitHub</span><span className="coming-soon">FIXED PROVIDER</span></div>
      </section>
      <section className="account-form-section">
        <label htmlFor="account-label" className="block text-sm font-medium text-slate-200">Account label <span className="font-normal text-slate-400">(optional)</span></label>
        <input ref={labelInput} id="account-label" name="account-label" className="account-label-input" type="text" placeholder="Personal or Work" value={label} onChange={event => setLabel(event.target.value)} aria-describedby="account-label-help" autoComplete="off" />
        <p id="account-label-help" className="mt-2 text-xs leading-5 text-slate-400">A display label only. GitHub account identity will come from verified GitHub responses.</p>
      </section>
      <section className="account-form-section" aria-labelledby="authorization-title">
        <h2 id="authorization-title" className="text-sm font-medium text-slate-200">GitHub authorization</h2>
        <p className="mt-3 text-sm leading-6 text-slate-400">GitHub authorization will be required to discover repository-owning accounts and verify access.</p>
        <button type="button" className="disabled-button mt-4" disabled aria-describedby="authorization-unavailable">Connect GitHub</button>
        <p id="authorization-unavailable" className="mt-2 text-xs leading-5 text-slate-400">GitHub authorization is unavailable in this milestone.</p>
      </section>
      <div className="pt-5">
        <p id="save-account-unavailable" className="text-xs leading-5 text-slate-400">Saving from this form requires verified GitHub identity and an authorized registration flow. That flow is not available yet; nothing entered here is saved.</p>
        <div className="mt-5 flex justify-end gap-3">
          <button type="button" className="cancel-button" onClick={cancel}>Cancel</button>
          <button type="submit" className="disabled-button" disabled aria-describedby="save-account-unavailable">Save Account</button>
        </div>
      </div>
    </form>
  </section>;
}
