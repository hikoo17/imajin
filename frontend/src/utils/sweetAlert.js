let sweetAlertPromise

function loadSweetAlert() {
  if (!sweetAlertPromise) {
    sweetAlertPromise = Promise.all([
      import('sweetalert2'),
      import('sweetalert2/dist/sweetalert2.min.css'),
    ]).then(([module]) => module.default)
  }
  return sweetAlertPromise
}

export async function showAlert(options) {
  const Swal = await loadSweetAlert()
  const dark = document.documentElement.classList.contains('dark')
  const resolvedOptions = typeof options === 'function' ? options(Swal) : options

  return Swal.fire({
    theme: dark ? 'dark' : 'light',
    confirmButtonColor: 'var(--imajin-action)',
    cancelButtonColor: '#52525b',
    background: 'rgb(var(--imajin-panel))',
    color: 'rgb(var(--imajin-copy))',
    heightAuto: false,
    ...resolvedOptions,
  })
}

export async function confirmAction({
  title,
  text,
  confirmText = 'Lanjutkan',
  danger = false,
}) {
  const result = await showAlert({
    title,
    text,
    icon: 'warning',
    showCancelButton: true,
    focusCancel: true,
    reverseButtons: true,
    confirmButtonText: confirmText,
    cancelButtonText: 'Batal',
    ...(danger && { confirmButtonColor: '#dc2626' }),
  })

  return result.isConfirmed
}
