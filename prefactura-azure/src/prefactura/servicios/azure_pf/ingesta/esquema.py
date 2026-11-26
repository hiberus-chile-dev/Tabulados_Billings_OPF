"""Correspondencia entre columnas Azure y atributos persistidos."""

COLUMNAS_ORIGEN = [
    ("A", "PartnerId", "partner_id"), ("B", "CustomerId", "customer_id"),
    ("C", "CustomerName", "customer_name"), ("D", "CustomerDomainName", "customer_domain_name"),
    ("E", "CustomerCountry", "customer_country"), ("F", "InvoiceNumber", "invoice_number"),
    ("G", "MpnId", "mpn_id"), ("H", "Tier2MpnId", "tier2_mpn_id"),
    ("I", "OrderId", "order_id"), ("J", "OrderDate", "order_date"),
    ("K", "ProductId", "product_id"), ("L", "SkuId", "sku_id"),
    ("M", "AvailabilityId", "availability_id"), ("N", "SkuName", "sku_name"),
    ("O", "ProductName", "product_name"), ("P", "ChargeType", "charge_type"),
    ("Q", "UnitPrice", "unit_price"), ("R", "Quantity", "quantity"),
    ("S", "Subtotal", "subtotal"), ("T", "TaxTotal", "tax_total"),
    ("U", "Total", "total"), ("V", "Currency", "currency"),
    ("W", "PriceAdjustmentDescription", "price_adjustment_description"),
    ("X", "PublisherName", "publisher_name"), ("Y", "PublisherId", "publisher_id"),
    ("Z", "SubscriptionDescription", "subscription_description"),
    ("AA", "SubscriptionId", "subscription_id"), ("AB", "ChargeStartDate", "charge_start_date"),
    ("AC", "ChargeEndDate", "charge_end_date"), ("AD", "TermAndBillingCycle", "term_and_billing_cycle"),
    ("AE", "EffectiveUnitPrice", "effective_unit_price"), ("AF", "UnitType", "unit_type"),
    ("AG", "AlternateId", "alternate_id"), ("AH", "BillableQuantity", "billable_quantity"),
    ("AI", "BillingFrequency", "billing_frequency"), ("AJ", "PricingCurrency", "pricing_currency"),
    ("AK", "PCToBCExchangeRate", "pc_to_bc_exchange_rate"),
    ("AL", "PCToBCExchangeRateDate", "pc_to_bc_exchange_rate_date"),
    ("AM", "MeterDescription", "meter_description"), ("AN", "ReservationOrderId", "reservation_order_id"),
    ("AO", "CreditReasonCode", "credit_reason_code"), ("AP", "SubscriptionStartDate", "subscription_start_date"),
    ("AQ", "SubscriptionEndDate", "subscription_end_date"), ("AR", "ReferenceId", "reference_id"),
    ("AS", "ProductQualifiers", "product_qualifiers"), ("AT", "PromotionId", "promotion_id"),
    ("AU", "ProductCategory", "product_category"),
]

EXPECTED_HEADERS = [header for _, header, _ in COLUMNAS_ORIGEN]

STRING_LENGTHS = {
    "partner_id": 100,
    "customer_id": 100,
    "customer_name": 250,
    "customer_domain_name": 150,
    "customer_country": 5,
    "invoice_number": 50,
    "order_id": 200,
    "product_id": 25,
    "sku_id": 25,
    "availability_id": 25,
    "sku_name": 250,
    "product_name": 255,
    "charge_type": 20,
    "currency": 5,
    "publisher_name": 100,
    "subscription_description": 250,
    "subscription_id": 250,
    "unit_type": 100,
    "alternate_id": 100,
    "billing_frequency": 20,
    "pricing_currency": 5,
    "promotion_id": 100,
    "product_category": 50,
}

INTEGER_FIELDS = {"mpn_id", "tier2_mpn_id", "publisher_id"}

DATE_FIELDS = {
    "order_date",
    "charge_start_date",
    "charge_end_date",
    "pc_to_bc_exchange_rate_date",
    "subscription_start_date",
    "subscription_end_date",
}

DECIMAL_FIELDS = {
    "unit_price",
    "quantity",
    "subtotal",
    "tax_total",
    "total",
    "effective_unit_price",
    "billable_quantity",
    "pc_to_bc_exchange_rate",
}

DECIMAL_PRECISIONS = {
    "unit_price": (24, 12),
    "quantity": (24, 10),
    "subtotal": (24, 6),
    "tax_total": (24, 6),
    "total": (24, 6),
    "effective_unit_price": (24, 12),
    "billable_quantity": (24, 10),
    "pc_to_bc_exchange_rate": (18, 8),
}

TEXT_FIELDS = {
    "price_adjustment_description",
    "term_and_billing_cycle",
    "meter_description",
    "reservation_order_id",
    "credit_reason_code",
    "reference_id",
    "product_qualifiers",
}
