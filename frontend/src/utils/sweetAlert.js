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
    confirmButtonColor: '#168b62',
    cancelButtonColor: dark ? '#40534a' : '#7b8982',
    background: dark ? '#111c17' : '#ffffff',
    color: dark ? '#edf4f0' : '#17231d',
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
    confirmButtonColor: danger ? '#dc2626' : '#168b62',
  })

  return result.isConfirmed
}
