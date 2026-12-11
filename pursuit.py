"""Walkable-grid navigation for the revealed creature."""
from functools import lru_cache
import heapq
import math

CELL = .42
NEIGHBORS = tuple((x,z,math.hypot(x,z)) for x,z in
                  ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)))


def line_clear(allowed,start,end):
    steps = max(1,math.ceil(math.dist(start,end)/.13))
    return all(allowed(start[0]+(end[0]-start[0])*i/steps,
                       start[1]+(end[1]-start[1])*i/steps) for i in range(1,steps+1))


def route_to(allowed,start,end):
    """Find a route around solid furniture and remove unnecessary grid corners."""
    if line_clear(allowed,start,end):
        return (end,)

    def world(cell):
        return cell[0]*CELL,cell[1]*CELL

    @lru_cache(maxsize=None)
    def open_cell(cell):
        x,z = world(cell)
        return -9.45<x<9.45 and -24.4<z<5.2 and allowed(x,z)

    def nearest(point):
        x,z = (round(value/CELL) for value in point)
        nearby = ((x+dx,z+dz) for dx in range(-2,3) for dz in range(-2,3))
        return min((cell for cell in nearby if open_cell(cell) and
                    line_clear(allowed,world(cell),point)),
                   key=lambda cell:math.dist(point,world(cell)),default=None)

    first,last = nearest(start),nearest(end)
    if first is None or last is None:
        return ()
    costs = {first:0.0}
    parent = {}
    frontier = [(math.dist(first,last),0.0,first)]
    while frontier:
        _,cost,current = heapq.heappop(frontier)
        if current==last:
            break
        if cost>costs[current]:
            continue
        x,z = current
        for dx,dz,distance in NEIGHBORS:
            next_cell = (x+dx,z+dz)
            new_cost = cost+distance
            if new_cost>=costs.get(next_cell,math.inf) or not open_cell(next_cell):
                continue
            if dx and dz and not (open_cell((x+dx,z)) and open_cell((x,z+dz))):
                continue
            if not line_clear(allowed,world(current),world(next_cell)):
                continue
            costs[next_cell] = new_cost
            parent[next_cell] = current
            heapq.heappush(frontier,(new_cost+math.dist(next_cell,last),new_cost,next_cell))
    else:
        return ()

    steps = []
    point = last
    while point!=first:
        steps.append(world(point))
        point = parent[point]
    candidates = [world(first),*reversed(steps),end]
    route = []
    point = start
    while candidates:
        furthest = 0
        for i,candidate in enumerate(candidates):
            if line_clear(allowed,point,candidate):
                furthest = i
            elif i>0:
                break
        point = candidates[furthest]
        route.append(point)
        del candidates[:furthest+1]
    return tuple(route)
