// Monthly cost budget on the resource group. A budget only sends alerts; it
// never stops spending. The real cost control is deleting the resource group
// between work sessions, since Bicep can rebuild it.

param budgetName string
param amount int
param startDate string
param alertEmails string[]

var thresholds = [
  { percent: 50, type: 'Actual' }
  { percent: 80, type: 'Actual' }
  { percent: 100, type: 'Actual' }
  { percent: 100, type: 'Forecasted' }
]

resource budget 'Microsoft.Consumption/budgets@2026-06-01' = {
  name: budgetName
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    notifications: toObject(
      thresholds,
      t => '${toLower(t.type)}-${t.percent}',
      t => {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: t.percent
        thresholdType: t.type
        contactEmails: alertEmails
      }
    )
  }
}
