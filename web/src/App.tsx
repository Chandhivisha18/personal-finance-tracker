import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import './App.css'
import {
  addGoalContribution as localAddGoalContribution,
  askLocalAssistant,
  createAccount as localCreateAccount,
  createBudget as localCreateBudget,
  createGoal as localCreateGoal,
  createLocalVault,
  createRecurring as localCreateRecurring,
  createTransaction as localCreateTransaction,
  dashboardSummary,
  exportLocalBackup,
  importLocalBackup,
  listAccounts,
  listBudgets,
  listCategories,
  listGoals,
  listRecurring,
  listTransactions,
  localVaultExists,
  lockLocalVault,
  processDueRecurring,
  unlockLocalVault,
  voidTransaction as localVoidTransaction,
} from './localStore'
import type { Account, Budget, Category, Dashboard, Goal, Recurring, Transaction } from './localStore'

type Session = { email: string }

type Page = 'Overview' | 'Transactions' | 'Accounts' | 'Budgets' | 'Goals' | 'Recurring' | 'Reports'

const CURRENT_DATE = new Date().toISOString().slice(0, 10)

function App() {
  const [email, setEmail] = useState('chandhivisha@gmail.com')
  const [password, setPassword] = useState('')
  const [session, setSession] = useState<Session | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [vaultExists, setVaultExists] = useState<boolean | null>(null)
  const [page, setPage] = useState<Page>('Overview')
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [accounts, setAccounts] = useState<Account[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [budgets, setBudgets] = useState<Budget[]>([])
  const [goals, setGoals] = useState<Goal[]>([])
  const [recurring, setRecurring] = useState<Recurring[]>([])
  const [aiQuestion, setAiQuestion] = useState('')
  const [aiAnswer, setAiAnswer] = useState('')
  const [aiPrivacy, setAiPrivacy] = useState('')
  const [aiLoading, setAiLoading] = useState(false)
  const [notice, setNotice] = useState('')

  const refreshAll = useCallback(async () => {
    if (!session) return
    await processDueRecurring()
    const [summary, accountRows, categoryRows, transactionRows, budgetRows, goalRows, recurringRows] = await Promise.all([
      dashboardSummary(),
      listAccounts(),
      listCategories(),
      listTransactions(),
      listBudgets(),
      listGoals(),
      listRecurring(),
    ])
    setDashboard(summary)
    setAccounts(accountRows)
    setCategories(categoryRows)
    setTransactions(transactionRows)
    setBudgets(budgetRows)
    setGoals(goalRows)
    setRecurring(recurringRows)
  }, [session])

  useEffect(() => {
    void localVaultExists().then(setVaultExists).catch((caught: unknown) => {
      setError(caught instanceof Error ? caught.message : 'Local storage is unavailable.')
      setVaultExists(false)
    })
  }, [])

  useEffect(() => {
    if (!session) return
    void Promise.resolve().then(refreshAll).catch((caught: unknown) => {
      setError(caught instanceof Error ? caught.message : 'Unable to read local data.')
    })
  }, [session, refreshAll])

  async function login(event: FormEvent) {
    event.preventDefault()
    setError('')
    setLoading(true)
    try {
      if (vaultExists) {
        await unlockLocalVault(email, password)
      } else {
        await createLocalVault(email, password)
        setVaultExists(true)
        setNotice('Encrypted offline vault created on this device')
      }
      setPassword('')
      setSession({ email: email.trim().toLowerCase() })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to sign in')
    } finally {
      setLoading(false)
    }
  }

  async function askAssistant(event: FormEvent) {
    event.preventDefault()
    if (!session || !aiQuestion.trim()) return
    setAiLoading(true)
    setAiAnswer('')
    try {
      const result = await askLocalAssistant(aiQuestion)
      setAiAnswer(`${result.answer}\nVerified value: ₹${result.value}`)
      setAiPrivacy(result.privacy)
    } catch (caught) {
      setAiAnswer(caught instanceof Error ? caught.message : 'Unable to use the assistant')
    } finally {
      setAiLoading(false)
    }
  }

  async function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      await localCreateAccount({
        name: String(form.get('name')),
        account_type: String(form.get('account_type')),
        opening_balance: String(form.get('opening_balance') || '0'),
      })
      formElement.reset()
      setNotice('Account saved securely on this device')
      await refreshAll()
      window.setTimeout(() => setNotice(''), 2600)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save account.')
    }
  }

  async function createTransaction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const type = String(form.get('transaction_type'))
    const payload = {
      transaction_type: type,
      amount: String(form.get('amount')),
      transaction_date: String(form.get('transaction_date')),
      account_id: String(form.get('account_id')),
      destination_account_id: String(form.get('destination_account_id') || '') || undefined,
      category_id: String(form.get('category_id') || '') || null,
      description: String(form.get('description') || '') || null,
    }
    try {
      await localCreateTransaction(payload)
      formElement.reset()
      setNotice('Transaction saved on this device')
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save transaction.')
    }
  }

  async function voidTransaction(id: string) {
    try {
      await localVoidTransaction(id)
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to reverse transaction.')
    }
  }

  async function createBudget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      await localCreateBudget({
        category_id: String(form.get('category_id') || '') || null,
        period_type: String(form.get('period_type')),
        amount: String(form.get('amount')),
        start_date: String(form.get('start_date')),
        end_date: String(form.get('end_date')),
      })
      formElement.reset()
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save budget.')
    }
  }

  async function createGoal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      await localCreateGoal({
        name: String(form.get('name')),
        target_amount: String(form.get('target_amount')),
        target_date: String(form.get('target_date')),
      })
      formElement.reset()
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save goal.')
    }
  }

  async function createRecurring(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    try {
      await localCreateRecurring({
        transaction_type: String(form.get('transaction_type')),
        amount: String(form.get('amount')),
        account_id: String(form.get('account_id')),
        category_id: String(form.get('category_id') || '') || null,
        frequency: String(form.get('frequency')),
        interval: 1,
        start_date: String(form.get('start_date')),
        description: String(form.get('description') || '') || null,
      })
      formElement.reset()
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to save recurring transaction.')
    }
  }

  async function exportReport(format: 'csv' | 'pdf') {
    try {
      if (format === 'pdf') {
        window.print()
        return
      }
      const rows = await listTransactions()
      const csv = [
        ['Date', 'Type', 'Description', 'Amount', 'Status'].join(','),
        ...rows.map((row) => [row.transaction_date, row.transaction_type, row.description ?? '', row.amount, row.status]
          .map((value) => `"${String(value).replaceAll('"', '""')}"`).join(',')),
      ].join('\r\n')
      const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
      const link = document.createElement('a')
      link.href = url
      link.download = 'personal-finance-transactions.csv'
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to export report.')
    }
  }

  async function downloadBackup() {
    try {
      const passphrase = window.prompt('Create a backup passphrase (at least 12 characters). You will need it to restore this file.')
      if (!passphrase) return
      if (passphrase.length < 12) throw new Error('Backup passphrase must be at least 12 characters.')
      const confirmation = window.prompt('Re-enter the backup passphrase to confirm.')
      if (confirmation !== passphrase) throw new Error('The backup passphrases did not match.')
      const blob = await exportLocalBackup(passphrase)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `personal-finance-device-backup-${CURRENT_DATE}.json`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to create backup.')
    }
  }

  async function restoreBackup(event: FormEvent<HTMLInputElement>) {
    const inputElement = event.currentTarget
    const file = inputElement.files?.[0]
    if (!file) return
    if (!window.confirm('Importing this backup replaces all financial records in the current device vault. Continue?')) {
      inputElement.value = ''
      return
    }
    try {
      const passphrase = window.prompt('Enter the passphrase used to encrypt this backup.')
      if (!passphrase) return
      await importLocalBackup(file, passphrase)
      await refreshAll()
      setNotice('Backup data imported on this device')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to import backup.')
    } finally {
      inputElement.value = ''
    }
  }

  async function contributeToGoal(goal: Goal) {
    const amount = window.prompt(`Contribution amount for ${goal.name} (INR)`)
    if (!amount) return
    try {
      await localAddGoalContribution(goal.id, amount)
      await refreshAll()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to record contribution.')
    }
  }

  if (!session) {
    if (vaultExists === null) {
      return <main className="shell"><section className="auth-card"><h2>Opening secure offline vault...</h2></section></main>
    }
    return (
      <main className="shell">
        <section className="brand-panel">
          <p className="eyebrow">Personal Finance</p>
          <h1>Your money, clearly understood.</h1>
          <p>Your private finance tracker works offline and stores encrypted data on this device.</p>
        </section>
        <section className="auth-card">
          <p className="eyebrow">Private device vault</p>
          <h2>{vaultExists ? 'Unlock your vault' : 'Create your offline vault'}</h2>
          <p className="subtitle">
            {vaultExists
              ? 'Enter the local credentials for this device.'
              : 'Your financial data will be encrypted and stored only in this browser or APK.'}
          </p>
          <form onSubmit={login}>
            <label>Email<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></label>
            <label>Local password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={vaultExists ? 'current-password' : 'new-password'} minLength={vaultExists ? undefined : 12} required /></label>
            {error && <p className="error" role="alert">{error}</p>}
            <button className="primary" type="submit" disabled={loading}>{loading ? 'Opening vault...' : vaultExists ? 'Unlock vault' : 'Create encrypted vault'}</button>
          </form>
          <p className="privacy">Device-only mode · no server · no account sync · data stays on this device</p>
        </section>
      </main>
    )
  }

  const expenseCategories = categories.filter((category) => category.category_type === 'expense')

  return (
    <main className="shell">
      <aside className="sidebar">
        <p className="eyebrow">Personal Finance</p>
        <nav>
          {(['Overview', 'Transactions', 'Accounts', 'Budgets', 'Goals', 'Recurring', 'Reports'] as Page[]).map((item) => (
            <button key={item} className={page === item ? 'nav-active' : ''} onClick={() => setPage(item)}>{item}</button>
          ))}
        </nav>
        <button className="signout" onClick={() => { lockLocalVault(); setPassword(''); setSession(null); setPage('Overview') }}>Lock vault</button>
      </aside>
      <section className="dashboard">
        <header className="dashboard-header"><div><p className="eyebrow">Encrypted · Device only</p><h1>{page}</h1></div><div className="header-account"><p className="owner">{session.email}</p><button className="lock-button" onClick={() => { lockLocalVault(); setPassword(''); setSession(null); setPage('Overview') }}>Lock vault</button></div></header>
        {notice && <div className="toast" role="status">{notice}</div>}
        {error && <div className="error-banner" role="alert">{error}<button onClick={() => setError('')}>Dismiss</button></div>}

        {page === 'Overview' && (
          <>
            <div className="quick-actions">
              <button onClick={() => setPage('Transactions')}><span>＋</span><div><strong>Add transaction</strong><small>Income, expense or transfer</small></div></button>
              <button onClick={() => setPage('Accounts')}><span>⌂</span><div><strong>Add account</strong><small>Create a bank, cash or wallet</small></div></button>
              <button onClick={() => setPage('Budgets')}><span>◷</span><div><strong>Set a budget</strong><small>Track spending limits</small></div></button>
            </div>
            <div className="metric-grid">
              <article className="metric-card"><span>Available balance</span><strong>₹{dashboard?.available_balance ?? '0.00'}</strong><small>Across active accounts</small></article>
              <article className="metric-card"><span>Total income</span><strong className="income">₹{dashboard?.total_income ?? '0.00'}</strong><small>This month</small></article>
              <article className="metric-card"><span>Total expenses</span><strong className="expense">₹{dashboard?.total_expenses ?? '0.00'}</strong><small>Refund-adjusted</small></article>
              <article className="metric-card"><span>Net cash flow</span><strong>₹{dashboard?.net_cash_flow ?? '0.00'}</strong><small>Income minus expenses</small></article>
            </div>
            <div className="dashboard-grid">
              <article className="panel"><h2>Recent transactions</h2>{dashboard?.recent_transactions.length ? dashboard.recent_transactions.map((transaction) => (
                <div className="transaction-row" key={transaction.id}><div><strong>{transaction.description || transaction.transaction_type}</strong><span>{transaction.transaction_date} · {transaction.status}</span></div><b className={transaction.transaction_type === 'income' ? 'income' : 'expense'}>{transaction.transaction_type === 'income' ? '+' : '-'}₹{transaction.amount}</b></div>
              )) : <p className="empty">No transactions recorded yet.</p>}</article>
              <article className="panel"><h2>Expense categories</h2>{dashboard?.category_expenditure.length ? dashboard.category_expenditure.map((category) => (
                <div className="category-row" key={category.category_name}><span>{category.category_name}</span><strong>₹{category.amount}</strong></div>
              )) : <p className="empty">No category expenses yet.</p>}</article>
            </div>
            <article className="panel ai-panel"><p className="eyebrow">Verified financial assistant</p><h2>Ask about your finances</h2><form className="ai-form" onSubmit={askAssistant}><input value={aiQuestion} onChange={(event) => setAiQuestion(event.target.value)} placeholder="How much did I spend this month?" /><button className="primary" disabled={aiLoading}>{aiLoading ? 'Calculating...' : 'Ask'}</button></form>{aiAnswer && <p className="ai-answer">{aiAnswer}</p>}{aiPrivacy && <p className="privacy">{aiPrivacy}</p>}</article>
          </>
        )}

        {page === 'Accounts' && (
          <div className="accounts-layout">
            <article className="panel account-form-card">
              <p className="eyebrow">New account</p>
              <h2>Add financial account</h2>
              <p className="panel-copy">Set an opening balance to begin tracking this account.</p>
              <form onSubmit={createAccount}>
                <label>Account name<input name="name" placeholder="e.g. HDFC Bank" required /></label>
                <label>Account type<select name="account_type"><option value="bank">Bank account</option><option value="cash">Cash</option><option value="wallet">Digital wallet</option><option value="credit_card">Credit card</option><option value="investment">Investment</option><option value="other">Other</option></select></label>
                <label>Opening balance<div className="currency-input"><span>₹</span><input name="opening_balance" type="number" step="0.01" defaultValue="0" /></div></label>
                <button className="primary account-submit">Create account</button>
              </form>
            </article>
            <article className="panel account-list-card">
              <div className="panel-heading"><div><p className="eyebrow">Portfolio</p><h2>Your accounts</h2></div><span className="count-badge">{accounts.length}</span></div>
              {accounts.length ? (
                <div className="account-grid">
                  {accounts.map((account, index) => (
                    <article className={`account-card account-tone-${index % 3}`} key={account.id}>
                      <div className="account-card-top"><span className="account-icon">{account.account_type === 'cash' ? '₹' : account.account_type === 'wallet' ? '◉' : '▰'}</span><span className={`status-dot ${account.is_active ? 'active' : ''}`}>{account.is_active ? 'Active' : 'Inactive'}</span></div>
                      <p>{account.name}</p>
                      <strong>₹{account.balance}</strong>
                      <small>{account.account_type.replace('_', ' ')}</small>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="empty-state">
                  <div className="empty-illustration"><span>₹</span></div>
                  <h3>No accounts yet</h3>
                  <p>Create your first bank account, wallet or cash account to start building your financial overview.</p>
                  <button className="secondary-action" onClick={() => document.querySelector<HTMLInputElement>('input[name="name"]')?.focus()}>Create first account</button>
                </div>
              )}
            </article>
          </div>
        )}

        {page === 'Transactions' && (
          <>
            <article className="panel"><h2>Add transaction or transfer</h2><form className="entry-grid" onSubmit={createTransaction}><label>Type<select name="transaction_type"><option value="expense">Expense</option><option value="income">Income</option><option value="transfer">Transfer</option></select></label><label>Amount<input name="amount" type="number" step="0.01" min="0.01" required /></label><label>Date<input name="transaction_date" type="date" defaultValue={CURRENT_DATE} required /></label><label>Account<select name="account_id" required>{accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}</select></label><label>Destination<select name="destination_account_id"><option value="">None</option>{accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}</select></label><label>Category<select name="category_id"><option value="">None</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><label className="wide">Description<input name="description" /></label><button className="primary wide">Save transaction</button></form></article>
            <article className="panel"><h2>Transaction history</h2>{transactions.map((transaction) => <div className="transaction-row" key={transaction.id}><div><strong>{transaction.description || transaction.transaction_type}</strong><span>{transaction.transaction_date} · {transaction.status}</span></div><div className="transaction-actions"><b>₹{transaction.amount}</b>{transaction.status === 'posted' && transaction.transaction_type !== 'reversal' && <button onClick={() => void voidTransaction(transaction.id)}>Void</button>}</div></div>)}</article>
          </>
        )}

        {page === 'Budgets' && (
          <div className="dashboard-grid"><article className="panel"><h2>Create budget</h2><form onSubmit={createBudget}><label>Category<select name="category_id"><option value="">Overall budget</option>{expenseCategories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><label>Period<select name="period_type"><option value="monthly">Monthly</option><option value="weekly">Weekly</option></select></label><label>Limit<input name="amount" type="number" step="0.01" min="0.01" required /></label><label>Start<input name="start_date" type="date" defaultValue={CURRENT_DATE} required /></label><label>End<input name="end_date" type="date" required /></label><button className="primary">Create budget</button></form></article><article className="panel"><h2>Budgets</h2>{budgets.map((budget) => <div className="budget-row" key={budget.id}><div><strong>{budget.category_id ? expenseCategories.find((category) => category.id === budget.category_id)?.name : 'Overall'}</strong><span>₹{budget.spent} spent of ₹{budget.amount}</span></div><div className="progress"><i style={{ width: `${Math.min(Number(budget.utilisation_percent), 100)}%` }} /></div><strong>{budget.utilisation_percent}% · {budget.alert_level === 'none' ? 'Normal' : `${budget.alert_level}% alert`}</strong></div>)}</article></div>
        )}

        {page === 'Goals' && (
          <div className="dashboard-grid"><article className="panel"><h2>Create savings goal</h2><form onSubmit={createGoal}><label>Name<input name="name" required /></label><label>Target amount<input name="target_amount" type="number" step="0.01" min="0.01" required /></label><label>Target date<input name="target_date" type="date" required /></label><button className="primary">Create goal</button></form></article><article className="panel"><h2>Savings goals</h2>{goals.length ? goals.map((goal) => <div className="budget-row" key={goal.id}><div><strong>{goal.name}</strong><span>₹{goal.contributed} of ₹{goal.target_amount}</span></div><div className="progress"><i style={{ width: `${Math.min(Number(goal.progress_percent), 100)}%` }} /></div><div className="goal-actions"><strong>{goal.progress_percent}%</strong><button className="secondary-action" onClick={() => void contributeToGoal(goal)}>Add contribution</button></div></div>) : <p className="empty">Create a savings goal to start tracking progress.</p>}</article></div>
        )}

        {page === 'Recurring' && (
          <div className="dashboard-grid"><article className="panel"><h2>Create recurring transaction</h2><form onSubmit={createRecurring}><label>Type<select name="transaction_type"><option value="expense">Expense</option><option value="income">Income</option></select></label><label>Amount<input name="amount" type="number" step="0.01" min="0.01" required /></label><label>Account<select name="account_id">{accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}</select></label><label>Category<select name="category_id"><option value="">None</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></label><label>Frequency<select name="frequency"><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label><label>Start date<input name="start_date" type="date" defaultValue={CURRENT_DATE} required /></label><label>Description<input name="description" /></label><button className="primary">Create recurring rule</button></form></article><article className="panel"><h2>Recurring rules</h2>{recurring.map((rule) => <div className="category-row" key={rule.id}><div><strong>{rule.description || rule.transaction_type}</strong><span>{rule.frequency} · next {rule.next_run_at}</span></div><strong>₹{rule.amount} · {rule.status}</strong></div>)}</article></div>
        )}

        {page === 'Reports' && (
          <article className="panel"><p className="eyebrow">Actual financial records</p><h2>Reports & device backups</h2><p>Exports are generated locally. CSV opens in spreadsheet apps; PDF uses your device's print/save dialog.</p><div className="report-actions"><button className="primary" onClick={() => void exportReport('csv')}>Download transactions CSV</button><button className="primary" onClick={() => void exportReport('pdf')}>Print / save PDF</button></div><div className="printable-report"><h3>Transaction report</h3>{transactions.length ? <div className="report-table-wrap"><table><thead><tr><th>Date</th><th>Type</th><th>Description</th><th>Amount</th><th>Status</th></tr></thead><tbody>{transactions.map((transaction) => <tr key={transaction.id}><td>{transaction.transaction_date}</td><td>{transaction.transaction_type}</td><td>{transaction.description || '—'}</td><td>₹{transaction.amount}</td><td>{transaction.status}</td></tr>)}</tbody></table></div> : <p className="empty">No transactions are available to report.</p>}</div><hr /><h3>Encrypted vault backup</h3><p>Backups are encrypted with a separate passphrase. Keep both the file and passphrase safe; restoring replaces this device's financial records.</p><div className="report-actions"><button className="primary" onClick={() => void downloadBackup()}>Export backup</button><label className="file-action">Import backup<input type="file" accept="application/json,.json" onChange={(event) => void restoreBackup(event)} /></label></div></article>
        )}
      </section>
    </main>
  )
}

export default App
