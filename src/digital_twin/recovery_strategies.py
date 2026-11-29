def get_recovery_strategies(
    daily_demand,
    supplier_lead_time,
    additional_delay,
    reorder_point,
    reorder_quantity,
):
    disrupted_demand = max(1, daily_demand)
    disrupted_lead_time = supplier_lead_time + additional_delay

    improved_point = max(
        reorder_point,
        disrupted_demand * 3,
    )

    improved_quantity = max(
        reorder_quantity,
        disrupted_demand * 7,
    )

    return {
        "early_replenishment": {
            "name": "Earlier Replenishment",
            "parameters": {
                "retailer_reorder_point": improved_point,
            },
        },

        "larger_orders": {
            "name": "Larger Replenishment Orders",
            "parameters": {
                "retailer_reorder_quantity": improved_quantity,
            },
        },

        "buffer_stock": {
            "name": "Increased Warehouse Buffer Stock",
            "parameters": {
                "warehouse_initial_stock": max(
                    300,
                    disrupted_demand * disrupted_lead_time,
                ),
            },
        },

        "expedited_delivery": {
            "name": "Expedited Delivery",
            "parameters": {
                "retailer_lead_time": 1,
            },
        },

        "alternative_supplier": {
            "name": "Alternative Supplier",
            "parameters": {
                "supplier_lead_time": min(
                    supplier_lead_time, 3
                ),
                "additional_delay": 0,
            },
        },

        "combined_recovery": {
            "name": "Combined Recovery Strategy",
            "parameters": {
                "retailer_reorder_point": improved_point,
                "retailer_reorder_quantity": improved_quantity,
                "warehouse_initial_stock": max(
                    300,
                    disrupted_demand * disrupted_lead_time,
                ),
                "warehouse_reorder_point": max(
                    200,
                    disrupted_demand * supplier_lead_time,
                ),
                "warehouse_reorder_quantity": max(
                    500,
                    disrupted_demand * 10,
                ),
                "retailer_lead_time": 1,
            },
        },
    }


def generate_recommendations(original, recommended):
    labels = {
        "retailer_reorder_point": "retailer reorder point",
        "retailer_reorder_quantity": "retailer reorder quantity",
        "warehouse_initial_stock": "initial warehouse buffer stock",
        "warehouse_reorder_point": "warehouse reorder point",
        "warehouse_reorder_quantity": "warehouse reorder quantity",
        "retailer_lead_time": "warehouse-to-retailer delivery time",
        "supplier_lead_time": "base supplier lead time",
        "additional_delay": "additional supplier delay",
    }

    recommendations = []

    for key, new_value in recommended.items():
        old_value = original.get(key)

        if old_value is None or old_value == new_value:
            continue

        action = (
            "Increase" if new_value > old_value
            else "Reduce"
        )

        unit = (
            "days"
            if key in (
                "retailer_lead_time",
                "supplier_lead_time",
                "additional_delay",
            )
            else "units"
        )

        label = labels.get(key, key.replace("_", " "))

        recommendations.append(
            f"{action} {label} from "
            f"{old_value} to {new_value} {unit}."
        )

    return recommendations