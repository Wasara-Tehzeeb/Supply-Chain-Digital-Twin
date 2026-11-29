import simpy

from src.digital_twin.network import SupplyChainNetwork
from src.digital_twin.auto_replenishment import AutomaticReplenishment
from src.digital_twin.warehouse_replenishment import WarehouseReplenishment


def simulate_scenario(
    daily_demand=28,
    supplier_lead_time=8,
    simulation_days=30,
    demand_increase=0,
    additional_delay=0,
    retailer_reorder_point=40,
    retailer_reorder_quantity=150,
    supplier_initial_stock=2000,
    warehouse_initial_stock=300,
    retailer_initial_stock=100,
    warehouse_reorder_point=200,
    warehouse_reorder_quantity=500,
    retailer_lead_time=3,
):
    daily_demand = round(
        daily_demand * (1 + demand_increase / 100)
    )

    supplier_lead_time += additional_delay

    env = simpy.Environment()
    network = SupplyChainNetwork(env)

    network.add_node("Supplier", initial_stock=supplier_initial_stock)
    network.add_node("Warehouse", initial_stock=warehouse_initial_stock)
    network.add_node("Retailer", initial_stock=retailer_initial_stock)

    retailer = AutomaticReplenishment(
        env=env,
        network=network,
        warehouse="Warehouse",
        retailer="Retailer",
        daily_demand=daily_demand,
        reorder_point=retailer_reorder_point,
        reorder_quantity=retailer_reorder_quantity,
        lead_time=retailer_lead_time,
    )

    warehouse = WarehouseReplenishment(
        env=env,
        network=network,
        supplier="Supplier",
        warehouse="Warehouse",
        reorder_point=warehouse_reorder_point,
        reorder_quantity=warehouse_reorder_quantity,
        lead_time=supplier_lead_time,
    )

    env.process(retailer.monitor_inventory())
    env.process(warehouse.monitor_warehouse())

    env.run(until=simulation_days)

    total_demand = retailer.total_demand
    fulfilled = retailer.total_fulfilled

    return {
        "simulation_days": simulation_days,
        "daily_demand": daily_demand,
        "supplier_lead_time": supplier_lead_time,
        "total_demand": total_demand,
        "fulfilled_demand": fulfilled,
        "unfulfilled_demand": total_demand - fulfilled,
        "stockout_days": retailer.stockout_days,
        "fulfillment_rate": round(
            fulfilled / total_demand * 100
            if total_demand > 0 else 0,
            2
        ),
        "final_inventory": {
            name: node.stock
            for name, node in network.nodes.items()
        },
        "total_shipments": len(network.shipments),
        "shipments": network.shipments,
    }


if __name__ == "__main__":
    import json

    result = simulate_scenario(
        demand_increase=30,
        additional_delay=3,
    )

    print(json.dumps(result, indent=4))