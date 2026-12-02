export type Account = {
  id: string
  name: string
  account_type: string
  opening_balance: string
  balance: string
  is_active: boolean
  created_at: string
}

export type Category = {
  id: string
  name: string
  category_type: string
  is_active: boolean
}

export type Transaction = {
  id: string
  transaction_type: string
  amount: string
  description: string | null
  transaction_date: string
  status: string
  account_id: string | null
  destination_account_id?: string | null
  category_id: string | null
  original_transaction_id?: string | null
  recurring_rule_id?: string
  recurring_date?: string
  version: number
}

export type Budget = {
  id: string
  category_id: string | null
  period_type: string
  amount: string
  start_date: string
  end_date: string
  spent: string
  remaining: string
  utilisation_percent: string
  alert_level: string
  is_active: boolean
}

export type Goal = {
  id: string
  name: string
  target_amount: string
  target_date: string
  contributed: string
  progress_percent: string
  status: string
}

export type Recurring = {
  id: string
  transaction_type: string
  amount: string
  account_id: string
  category_id: string | null
  frequency: string
  interval: number
  start_date: string
  next_run_at: string
  day_of_month?: number
  status: string
  description: string | null
}

export type Dashboard = {
  total_income: string
  total_expenses: string
  net_cash_flow: string
  available_balance: string
  savings_rate: string | null
  recent_transactions: Transaction[]
  account_balances: Array<{ id: string; name: string; balance: string }>
  category_expenditure: Array<{ category_name: string; amount: string }>
}

type EncryptedRow = { id: string; iv: Uint8Array; data: Uint8Array }
type OwnerRecord = { id: 'owner'; email: string; salt: Uint8Array; verifier: Uint8Array }

const DATABASE_NAME = 'personal-finance-device-only'
const DATABASE_VERSION = 1
const ENCRYPTED_STORES = ['accounts', 'categories', 'transactions', 'budgets', 'goals', 'contributions', 'recurring']
const DEFAULT_CATEGORIES = [
  ...['Food and beverages', 'Rent and accommodation', 'Transportation', 'Shopping', 'Healthcare', 'Education', 'Entertainment', 'Utilities', 'Subscriptions', 'Personal care', 'Travel', 'Miscellaneous'].map((name) => ({ name, category_type: 'expense' })),
  ...['Salary', 'Freelancing', 'Business income', 'Interest', 'Gifts', 'Refunds', 'Other income'].map((name) => ({ name, category_type: 'income' })),
]

let databasePromise: Promise<IDBDatabase> | null = null
let encryptionKey: CryptoKey | null = null

function openDatabase(): Promise<IDBDatabase> {
  if (databasePromise) return databasePromise
  databasePromise = new Promise((resolve, reject) => {
    if (!('indexedDB' in window)) {
      reject(new Error('This app environment does not support local IndexedDB storage.'))
      return
    }
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION)
    request.onupgradeneeded = () => {
      const database = request.result
      database.createObjectStore('owner', { keyPath: 'id' })
      for (const store of ENCRYPTED_STORES) database.createObjectStore(store, { keyPath: 'id' })
    }
    request.onsuccess = () => {
      const database = request.result
      database.onversionchange = () => {
        database.close()
        databasePromise = null
      }
      resolve(database)
    }
    request.onerror = () => {
      databasePromise = null
      reject(request.error ?? new Error('Unable to open local database'))
    }
  })
  return databasePromise
}

function toArrayBuffer(bytes: Uint8Array): ArrayBuffer {
  return new Uint8Array(bytes).buffer
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000))
  }
  return btoa(binary)
}

function base64ToBytes(value: string): Uint8Array {
  return Uint8Array.from(atob(value), (character) => character.charCodeAt(0))
}

async function deriveCredentials(password: string, salt: Uint8Array) {
  if (!globalThis.crypto?.subtle) {
    throw new Error('Secure local encryption is unavailable in this app container. Use a converter that supports Web Crypto and IndexedDB.')
  }
  const material = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits'])
  const bits = new Uint8Array(await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt: toArrayBuffer(salt), iterations: 310_000, hash: 'SHA-256' },
    material,
    512,
  ))
  const verifier = new Uint8Array(await crypto.subtle.digest('SHA-256', bits.slice(0, 32)))
  const key = await crypto.subtle.importKey('raw', bits.slice(32), { name: 'AES-GCM' }, false, ['encrypt', 'decrypt'])
  bits.fill(0)
  return { verifier, key }
}

async function readOwner(): Promise<OwnerRecord | undefined> {
  const database = await openDatabase()
  return new Promise((resolve, reject) => {
    const request = database.transaction('owner', 'readonly').objectStore('owner').get('owner')
    request.onsuccess = () => resolve(request.result as OwnerRecord | undefined)
    request.onerror = () => reject(request.error)
  })
}

async function writeOwner(owner: OwnerRecord): Promise<void> {
  const database = await openDatabase()
  await new Promise<void>((resolve, reject) => {
    const transaction = database.transaction('owner', 'readwrite')
    transaction.objectStore('owner').put(owner)
    transaction.oncomplete = () => resolve()
    transaction.onerror = () => reject(transaction.error)
  })
}

export async function localVaultExists(): Promise<boolean> {
  return Boolean(await readOwner())
}

export async function createLocalVault(email: string, password: string): Promise<void> {
  if (await localVaultExists()) throw new Error('This device already has a local vault. Sign in instead.')
  if (password.length < 12 || password.toLowerCase() === email.trim().toLowerCase()) {
    throw new Error('Choose a unique password with at least 12 characters; do not use your email as the password.')
  }
  const salt = crypto.getRandomValues(new Uint8Array(16))
  const derived = await deriveCredentials(password, salt)
  await writeOwner({ id: 'owner', email: email.trim().toLowerCase(), salt, verifier: derived.verifier })
  encryptionKey = derived.key
  await seedDefaultCategories()
}

export async function unlockLocalVault(email: string, password: string): Promise<void> {
  const owner = await readOwner()
  if (!owner || owner.email !== email.trim().toLowerCase()) throw new Error('Email or local password is incorrect.')
  const derived = await deriveCredentials(password, owner.salt)
  const valid = owner.verifier.length === derived.verifier.length
    && owner.verifier.every((value, index) => value === derived.verifier[index])
  if (!valid) throw new Error('Email or local password is incorrect.')
  encryptionKey = derived.key
}

export function lockLocalVault(): void {
  encryptionKey = null
}

function requireKey(): CryptoKey {
  if (!encryptionKey) throw new Error('Unlock this device vault to access financial data.')
  return encryptionKey
}

async function readStore<T extends { id: string }>(storeName: string): Promise<T[]> {
  const key = requireKey()
  const database = await openDatabase()
  const encryptedRows = await new Promise<EncryptedRow[]>((resolve, reject) => {
    const request = database.transaction(storeName, 'readonly').objectStore(storeName).getAll()
    request.onsuccess = () => resolve(request.result as EncryptedRow[])
    request.onerror = () => reject(request.error)
  })
  return Promise.all(encryptedRows.map(async (row) => {
    const decrypted = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: toArrayBuffer(row.iv) },
      key,
      toArrayBuffer(row.data),
    )
    return JSON.parse(new TextDecoder().decode(decrypted)) as T
  }))
}

async function writeStore<T extends { id: string }>(storeName: string, value: T): Promise<void> {
  const key = requireKey()
  const database = await openDatabase()
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const data = new Uint8Array(await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv: toArrayBuffer(iv) },
    key,
    new TextEncoder().encode(JSON.stringify(value)),
  ))
  await new Promise<void>((resolve, reject) => {
    const transaction = database.transaction(storeName, 'readwrite')
    transaction.objectStore(storeName).put({ id: value.id, iv, data } satisfies EncryptedRow)
    transaction.oncomplete = () => resolve()
    transaction.onerror = () => reject(transaction.error)
  })
}

function id(): string {
  return crypto.randomUUID()
}

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

function isValidDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year, month, day] = value.split('-').map(Number)
  return new Date(Date.UTC(year, month - 1, day)).toISOString().slice(0, 10) === value
}

async function seedDefaultCategories(): Promise<void> {
  for (const category of DEFAULT_CATEGORIES) {
    await writeStore('categories', {
      id: id(),
      ...category,
      is_active: true,
    })
  }
}

export async function listCategories(): Promise<Category[]> {
  return (await readStore<Category>('categories')).sort((a, b) => a.name.localeCompare(b.name))
}

export async function listTransactions(): Promise<Transaction[]> {
  return (await readStore<Transaction>('transactions')).sort((a, b) => b.transaction_date.localeCompare(a.transaction_date))
}

export async function listAccounts(): Promise<Account[]> {
  const accounts = await readStore<Account>('accounts')
  const transactions = await readStore<Transaction>('transactions')
  return accounts.map((account) => ({
    ...account,
    balance: balanceFor(account, transactions),
  }))
}

function balanceFor(account: Account, transactions: Transaction[]): string {
  let value = Number(account.opening_balance)
  for (const transaction of transactions) {
    if (transaction.status !== 'posted') continue
    if (transaction.account_id === account.id) {
      if (transaction.transaction_type === 'income' || transaction.transaction_type === 'refund') value += Number(transaction.amount)
      if (transaction.transaction_type === 'expense' || transaction.transaction_type === 'transfer') value -= Number(transaction.amount)
    }
    if (transaction.destination_account_id === account.id && transaction.transaction_type === 'transfer') value += Number(transaction.amount)
  }
  return value.toFixed(2)
}

export async function dashboardSummary(): Promise<Dashboard> {
  const [accounts, transactions, categories] = await Promise.all([listAccounts(), listTransactions(), listCategories()])
  const month = today().slice(0, 7)
  const period = transactions.filter((item) => item.status === 'posted' && item.transaction_date.startsWith(month))
  const income = period.filter((item) => item.transaction_type === 'income').reduce((sum, item) => sum + Number(item.amount), 0)
  const grossExpenses = period.filter((item) => item.transaction_type === 'expense').reduce((sum, item) => sum + Number(item.amount), 0)
  const refunds = period.filter((item) => item.transaction_type === 'refund').reduce((sum, item) => sum + Number(item.amount), 0)
  const expenses = Math.max(0, grossExpenses - refunds)
  const categoryTotals = new Map<string, number>()
  for (const transaction of period) {
    if (transaction.transaction_type === 'expense' && transaction.category_id) {
      categoryTotals.set(transaction.category_id, (categoryTotals.get(transaction.category_id) ?? 0) + Number(transaction.amount))
    } else if (transaction.transaction_type === 'refund' && transaction.category_id) {
      categoryTotals.set(transaction.category_id, Math.max(0, (categoryTotals.get(transaction.category_id) ?? 0) - Number(transaction.amount)))
    }
  }
  return {
    total_income: income.toFixed(2),
    total_expenses: expenses.toFixed(2),
    net_cash_flow: (income - expenses).toFixed(2),
    available_balance: accounts.filter((account) => account.is_active).reduce((sum, account) => sum + Number(account.balance), 0).toFixed(2),
    savings_rate: income ? (((income - expenses) / income) * 100).toFixed(2) : null,
    recent_transactions: transactions.slice(0, 8),
    account_balances: accounts.map(({ id: accountId, name, balance }) => ({ id: accountId, name, balance })),
    category_expenditure: [...categoryTotals.entries()].map(([categoryId, amount]) => ({
      category_name: categories.find((category) => category.id === categoryId)?.name ?? 'Uncategorized',
      amount: amount.toFixed(2),
    })).sort((a, b) => Number(b.amount) - Number(a.amount)),
  }
}

export async function createAccount(input: { name: string; account_type: string; opening_balance: string }): Promise<void> {
  const openingBalance = Number(input.opening_balance)
  if (!input.name.trim() || !Number.isFinite(openingBalance) || openingBalance < 0) {
    throw new Error('Enter an account name and a valid non-negative opening balance.')
  }
  if (!['bank', 'cash', 'wallet', 'credit_card', 'investment', 'other'].includes(input.account_type)) {
    throw new Error('Choose a supported account type.')
  }
  await writeStore('accounts', {
    id: id(),
    ...input,
    name: input.name.trim(),
    opening_balance: openingBalance.toFixed(2),
    balance: openingBalance.toFixed(2),
    is_active: true,
    created_at: new Date().toISOString(),
  })
}

export async function createTransaction(input: {
  transaction_type: string
  amount: string
  transaction_date: string
  account_id: string
  destination_account_id?: string
  category_id: string | null
  description: string | null
}): Promise<void> {
  if (!Number.isFinite(Number(input.amount)) || Number(input.amount) <= 0) throw new Error('Amount must be greater than zero.')
  if (!['income', 'expense', 'transfer'].includes(input.transaction_type)) throw new Error('Choose a supported transaction type.')
  if (!isValidDate(input.transaction_date)) throw new Error('Choose a valid transaction date.')
  const accounts = await listAccounts()
  if (!accounts.some((account) => account.id === input.account_id && account.is_active)) throw new Error('Select an active account.')
  if (input.transaction_type === 'transfer') {
    if (!input.destination_account_id || input.destination_account_id === input.account_id) throw new Error('Choose two different accounts for a transfer.')
    if (!accounts.some((account) => account.id === input.destination_account_id && account.is_active)) throw new Error('Select an active destination account.')
  }
  if (input.transaction_type === 'transfer') {
    input = { ...input, category_id: null }
  } else if (input.category_id) {
    const category = (await listCategories()).find((item) => item.id === input.category_id)
    const expected = input.transaction_type === 'income' ? 'income' : 'expense'
    if (!category || category.category_type !== expected) {
      throw new Error('Category type does not match the transaction.')
    }
  }
  await writeStore('transactions', {
    id: id(),
    ...input,
    status: 'posted',
    original_transaction_id: null,
    version: 1,
  })
}

export async function voidTransaction(transactionId: string): Promise<void> {
  const transactions = await readStore<Transaction>('transactions')
  const original = transactions.find((item) => item.id === transactionId)
  if (!original || original.status !== 'posted') throw new Error('Only posted transactions can be voided.')
  await writeStore('transactions', { ...original, status: 'voided', version: original.version + 1 })
  await writeStore('transactions', {
    ...original,
    id: id(),
    transaction_type: 'reversal',
    description: `Reversal of ${original.description ?? original.transaction_type}`,
    original_transaction_id: original.id,
    version: 1,
  })
}

export async function listBudgets(): Promise<Budget[]> {
  const [budgets, transactions] = await Promise.all([readStore<Budget>('budgets'), listTransactions()])
  return budgets.map((budget) => {
    const eligible = transactions.filter((transaction) =>
      transaction.status === 'posted'
      && transaction.transaction_date >= budget.start_date
      && transaction.transaction_date <= budget.end_date
      && (!budget.category_id || transaction.category_id === budget.category_id),
    )
    const spent = Math.max(0, eligible.reduce((sum, item) => {
      if (item.transaction_type === 'expense') return sum + Number(item.amount)
      if (item.transaction_type === 'refund') return sum - Number(item.amount)
      return sum
    }, 0))
    const utilisation = Number(budget.amount) ? (spent / Number(budget.amount)) * 100 : 0
    return {
      ...budget,
      spent: spent.toFixed(2),
      remaining: (Number(budget.amount) - spent).toFixed(2),
      utilisation_percent: utilisation.toFixed(2),
      alert_level: utilisation >= 100 ? '100' : utilisation >= 90 ? '90' : utilisation >= 75 ? '75' : 'none',
    }
  })
}

export async function createBudget(input: Omit<Budget, 'id' | 'spent' | 'remaining' | 'utilisation_percent' | 'alert_level' | 'is_active'>): Promise<void> {
  if (!Number.isFinite(Number(input.amount)) || Number(input.amount) <= 0
    || !isValidDate(input.start_date) || !isValidDate(input.end_date) || input.end_date < input.start_date) {
    throw new Error('Check the budget limit and date range.')
  }
  if (!['weekly', 'monthly'].includes(input.period_type)) throw new Error('Choose a supported budget period.')
  if (input.category_id) {
    const category = (await listCategories()).find((item) => item.id === input.category_id && item.category_type === 'expense')
    if (!category) throw new Error('Choose an active expense category.')
  }
  await writeStore('budgets', { ...input, id: id(), is_active: true, spent: '0', remaining: input.amount, utilisation_percent: '0', alert_level: 'none' })
}

async function goalProgress(goal: Omit<Goal, 'contributed' | 'progress_percent'>): Promise<Goal> {
  const contributions = await readStore<{ id: string; goal_id: string; amount: string }>('contributions')
  const total = contributions.filter((item) => item.goal_id === goal.id).reduce((sum, item) => sum + Number(item.amount), 0)
  return { ...goal, contributed: total.toFixed(2), progress_percent: (total / Number(goal.target_amount) * 100).toFixed(2) }
}

export async function listGoals(): Promise<Goal[]> {
  const goals = await readStore<Omit<Goal, 'contributed' | 'progress_percent'>>('goals')
  return Promise.all(goals.map(goalProgress))
}

export async function createGoal(input: { name: string; target_amount: string; target_date: string }): Promise<void> {
  if (!input.name.trim() || !Number.isFinite(Number(input.target_amount)) || Number(input.target_amount) <= 0
    || !isValidDate(input.target_date)) {
    throw new Error('Enter a goal name and a positive target amount.')
  }
  await writeStore('goals', { ...input, name: input.name.trim(), id: id(), status: 'active' })
}

export async function addGoalContribution(goalId: string, amount: string): Promise<void> {
  const goal = (await listGoals()).find((item) => item.id === goalId)
  if (!goal || !Number.isFinite(Number(amount)) || Number(amount) <= 0) throw new Error('Choose a goal and a positive contribution.')
  await writeStore('contributions', { id: id(), goal_id: goalId, amount, created_at: new Date().toISOString() })
}

export async function listRecurring(): Promise<Recurring[]> {
  return (await readStore<Recurring>('recurring')).sort((a, b) => a.next_run_at.localeCompare(b.next_run_at))
}

export async function createRecurring(input: Omit<Recurring, 'id' | 'next_run_at' | 'status'>): Promise<void> {
  if (!Number.isFinite(Number(input.amount)) || Number(input.amount) <= 0 || !Number.isInteger(input.interval) || input.interval < 1) {
    throw new Error('Enter a positive amount and recurrence interval.')
  }
  if (!['daily', 'weekly', 'monthly', 'yearly'].includes(input.frequency)) {
    throw new Error('Choose a supported recurrence frequency.')
  }
  if (!['income', 'expense'].includes(input.transaction_type)) {
    throw new Error('Choose a supported recurring transaction type.')
  }
  const accounts = await listAccounts()
  if (!accounts.some((account) => account.id === input.account_id && account.is_active)) {
    throw new Error('Select an active account for the recurring transaction.')
  }
  if (!isValidDate(input.start_date)) {
    throw new Error('Choose a valid start date.')
  }
  const day = Number(input.start_date.slice(-2))
  if (input.category_id) {
    const category = (await listCategories()).find((item) => item.id === input.category_id)
    const expected = input.transaction_type === 'income' ? 'income' : 'expense'
    if (!category || category.category_type !== expected) throw new Error('Category type does not match the recurring transaction.')
  }
  await writeStore('recurring', {
    ...input,
    id: id(),
    next_run_at: input.start_date,
    day_of_month: day,
    status: 'active',
  })
}

function advanceRecurringDate(rule: Recurring): string {
  const [year, month, day] = rule.next_run_at.split('-').map(Number)
  const interval = rule.interval
  let next: Date
  if (rule.frequency === 'daily' || rule.frequency === 'weekly') {
    next = new Date(Date.UTC(year, month - 1, day + interval * (rule.frequency === 'weekly' ? 7 : 1)))
  } else if (rule.frequency === 'monthly') {
    const target = new Date(Date.UTC(year, month - 1 + interval, 1))
    const anchorDay = rule.day_of_month ?? day
    const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate()
    target.setUTCDate(Math.min(anchorDay, lastDay))
    next = target
  } else if (rule.frequency === 'yearly') {
    const anchorDay = rule.day_of_month ?? day
    const lastDay = new Date(Date.UTC(year + interval, month, 0)).getUTCDate()
    next = new Date(Date.UTC(year + interval, month - 1, Math.min(anchorDay, lastDay)))
  } else {
    throw new Error(`Unsupported recurring frequency: ${rule.frequency}`)
  }
  return next.toISOString().slice(0, 10)
}

export async function processDueRecurring(): Promise<void> {
  const rules = await readStore<Recurring>('recurring')
  const transactions = await readStore<Transaction>('transactions')
  const currentDate = today()
  for (const rule of rules) {
    if (rule.status !== 'active') continue
    let runs = 0
    while (rule.next_run_at <= currentDate) {
      if (runs >= 500) throw new Error(`Recurring rule ${rule.id} has more than 500 overdue occurrences. Review it before continuing.`)
      const occurrenceDate = rule.next_run_at
      const alreadyPosted = transactions.some((transaction) =>
        transaction.recurring_rule_id === rule.id && transaction.recurring_date === occurrenceDate,
      )
      if (!alreadyPosted) {
        const transaction: Transaction = {
          id: `recurring-${rule.id}-${occurrenceDate}`,
          transaction_type: rule.transaction_type,
          amount: rule.amount,
          description: rule.description,
          transaction_date: occurrenceDate,
          status: 'posted',
          account_id: rule.account_id,
          category_id: rule.category_id,
          recurring_rule_id: rule.id,
          recurring_date: occurrenceDate,
          version: 1,
        }
        await writeStore('transactions', transaction)
        transactions.push(transaction)
      }
      rule.next_run_at = advanceRecurringDate(rule)
      await writeStore('recurring', rule)
      runs += 1
    }
  }
}

export async function askLocalAssistant(question: string): Promise<{ answer: string; value: string; privacy: string }> {
  const data = await dashboardSummary()
  const lowered = question.toLowerCase()
  const value = lowered.includes('income') ? data.total_income
    : lowered.includes('balance') || lowered.includes('have') ? data.available_balance
      : lowered.includes('saving') ? data.net_cash_flow
        : data.total_expenses
  const metric = lowered.includes('income') ? 'income'
    : lowered.includes('balance') || lowered.includes('have') ? 'account balance'
      : lowered.includes('saving') ? 'net cash flow'
        : 'expenses'
  return {
    answer: `Your recorded ${metric} for this month is ₹${value}. This is calculated locally from this device's posted records; transfers are excluded from income and expenses.`,
    value,
    privacy: 'Offline mode: data and calculations stay on this device. No network request was made.',
  }
}

export async function exportLocalBackup(passphrase: string): Promise<Blob> {
  if (passphrase.length < 12) throw new Error('Backup passphrase must be at least 12 characters.')
  const [accounts, categories, transactions, budgets, goals, contributions, recurring] = await Promise.all([
    readStore<Account>('accounts'),
    readStore<Category>('categories'),
    readStore<Transaction>('transactions'),
    readStore<Budget>('budgets'),
    readStore<Omit<Goal, 'contributed' | 'progress_percent'>>('goals'),
    readStore<{ id: string; goal_id: string; amount: string; created_at: string }>('contributions'),
    readStore<Recurring>('recurring'),
  ])
  const salt = crypto.getRandomValues(new Uint8Array(16))
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const { key } = await deriveCredentials(passphrase, salt)
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv: toArrayBuffer(iv) },
    key,
    new TextEncoder().encode(JSON.stringify({
      version: 1,
      exported_at: new Date().toISOString(),
      accounts,
      categories,
      transactions,
      budgets,
      goals,
      contributions,
      recurring,
    })),
  ))
  return new Blob([JSON.stringify({
    format: 'encrypted-device-backup',
    version: 1,
    salt: bytesToBase64(salt),
    iv: bytesToBase64(iv),
    ciphertext: bytesToBase64(ciphertext),
  })], { type: 'application/json' })
}

export async function importLocalBackup(file: File, passphrase: string): Promise<void> {
  const envelope: unknown = JSON.parse(await file.text())
  if (!envelope || typeof envelope !== 'object' || Array.isArray(envelope)) {
    throw new Error('Invalid backup file.')
  }
  const wrapper = envelope as Record<string, unknown>
  if (
    wrapper.format !== 'encrypted-device-backup'
    || wrapper.version !== 1
    || typeof wrapper.salt !== 'string'
    || typeof wrapper.iv !== 'string'
    || typeof wrapper.ciphertext !== 'string'
  ) {
    throw new Error('Unsupported or invalid encrypted backup format.')
  }
  let backup: Record<string, unknown>
  try {
    const salt = base64ToBytes(wrapper.salt)
    const iv = base64ToBytes(wrapper.iv)
    const { key } = await deriveCredentials(passphrase, salt)
    const plaintext = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: toArrayBuffer(iv) },
      key,
      toArrayBuffer(base64ToBytes(wrapper.ciphertext)),
    )
    const content: unknown = JSON.parse(new TextDecoder().decode(plaintext))
    if (!content || typeof content !== 'object' || Array.isArray(content)) throw new Error('Invalid backup contents.')
    backup = content as Record<string, unknown>
  } catch {
    throw new Error('Unable to decrypt backup. Check the backup passphrase and file integrity.')
  }
  if (backup.version !== 1) throw new Error('Unsupported or invalid backup version.')
  const storeNames = ['accounts', 'categories', 'transactions', 'budgets', 'goals', 'contributions', 'recurring']
  const rowsByStore = new Map<string, Array<{ id: string }>>()
  for (const storeName of storeNames) {
    const rows = backup[storeName]
    if (!Array.isArray(rows) || rows.some((row) =>
      !row || typeof row !== 'object' || typeof row.id !== 'string' || row.id.length === 0,
    )) {
      throw new Error(`Backup contains invalid ${storeName} data.`)
    }
    rowsByStore.set(storeName, rows as Array<{ id: string }>)
  }

  const key = requireKey()
  const encryptedByStore = new Map<string, EncryptedRow[]>()
  for (const storeName of storeNames) {
    const encryptedRows = await Promise.all((rowsByStore.get(storeName) ?? []).map(async (row) => {
      const iv = crypto.getRandomValues(new Uint8Array(12))
      const data = new Uint8Array(await crypto.subtle.encrypt(
        { name: 'AES-GCM', iv: toArrayBuffer(iv) },
        key,
        new TextEncoder().encode(JSON.stringify(row)),
      ))
      return { id: row.id, iv, data }
    }))
    encryptedByStore.set(storeName, encryptedRows)
  }

  const database = await openDatabase()
  await new Promise<void>((resolve, reject) => {
    const transaction = database.transaction(storeNames, 'readwrite')
    for (const storeName of storeNames) {
      const store = transaction.objectStore(storeName)
      store.clear()
      for (const row of encryptedByStore.get(storeName) ?? []) store.put(row)
    }
    transaction.oncomplete = () => resolve()
    transaction.onerror = () => reject(transaction.error ?? new Error('Unable to restore backup.'))
    transaction.onabort = () => reject(transaction.error ?? new Error('Backup restore was cancelled.'))
  })
}
