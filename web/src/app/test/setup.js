import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach } from 'vitest'
import { installFakes, resetFakes } from './fakes.js'

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  window.location.hash = ''
  installFakes()
})
afterEach(() => {
  cleanup()
  resetFakes()
})
